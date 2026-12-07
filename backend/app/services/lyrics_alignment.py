"""
Lyrics alignment service — forced alignment of known LRC text to vocals audio.

Uses WhisperX's forced alignment pipeline (wav2vec2 phoneme model) to map
existing LRC lines to word-level timestamps. No Whisper ASR transcription is
run; the LRC text is fed directly as input segments, making this fast and
accurate since the correct words are already known.

The wav2vec2 alignment model (~360 MB) is downloaded on first use and cached
by HuggingFace in ~/.cache/huggingface/.
"""

import logging
import os
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any, TypedDict, TypeVar

import numpy as np

from app.services.audio import load_sung_vocals
from app.services.gpu_idle_cleanup import begin_gpu_activity, end_gpu_activity
from app.services.gpu_memory import is_cuda_out_of_memory
from app.services.lyrics_analysis import LrcLine, parse_lrc_lines
from app.services.lyrics_timing import log_lyrics_event

logger = logging.getLogger(__name__)

_Word = TypeVar("_Word", bound=Mapping[str, Any])


# Audio and models loaded inside shared_alignment_inputs(), reused by every
# alignment in that block instead of loading them again each time.
_shared_inputs: ContextVar[dict | None] = ContextVar(
    "lyrics_alignment_shared_inputs", default=None
)


@contextmanager
def shared_alignment_inputs():
    """Load each song's vocals and each alignment model once in this block.

    A lyrics run lines up several options against the same vocals; without
    this every one reloads, resamples and loads the model again.
    """
    token = _shared_inputs.set({})
    try:
        yield
    finally:
        _shared_inputs.reset(token)


_INSTR_MIN_GAP_SECONDS = 6.0
_INSTR_LEAD_IN_SECONDS = 1.5


def _song_id_from_vocals_path(vocals_path: Path) -> str:
    return vocals_path.parent.name


def _is_cuda_device(device: str) -> bool:
    return str(device).lower().startswith("cuda")


def _resolve_alignment_device(device: str | None = None) -> str:
    requested_device = (device or "auto").strip()
    if not requested_device:
        requested_device = "auto"

    if requested_device.lower() != "auto":
        return requested_device

    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        logger.warning(
            "Falling back to CPU for lyrics alignment device resolution", exc_info=True
        )
        return "cpu"


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


class AlignedWord(TypedDict):
    word: str
    start: float  # seconds
    end: float  # seconds
    score: float
    line_index: int  # which LRC line this word belongs to


class InstrumentalInterval(TypedDict):
    start: float  # seconds
    end: float  # seconds
    duration: float  # seconds
    lead_in_start: float  # seconds
    next_line_index: int  # line index of next lyric line
    confidence: float
    source: str


class AlignmentResult(TypedDict):
    words: list[AlignedWord]
    instrumental_intervals: list[InstrumentalInterval]
    language: str
    aligned_at: str
    word_count: int
    line_count: int
    mean_score: float  # average confidence across all aligned words


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _lrc_lines_to_segments(lrc_lines: list[LrcLine]) -> list[dict]:
    """
    Convert parsed LRC lines into the segment format expected by whisperx.align().

    Each segment needs "text", "start" (seconds), and "end" (seconds).
    For the end time, use the next line's start timestamp.
    The final line gets a generous 10-second window.
    """
    segments = []
    content_lines = [l for l in lrc_lines if l["text"].strip()]

    for i, line in enumerate(content_lines):
        start_s = line["timestamp"]

        if i + 1 < len(content_lines):
            # End at next line's start, clamped to at least 0.5s window
            end_s = max(start_s + 0.5, content_lines[i + 1]["timestamp"])
        else:
            end_s = start_s + 10.0  # generous window for the last line

        segments.append(
            {
                "text": line["text"].strip(),
                "start": start_s,
                "end": end_s,
            }
        )

    return segments


def _content_line_indices(lrc_lines: list[LrcLine]) -> list[int]:
    """
    Positions within `lrc_lines` (which includes blank lines) of each
    non-blank line, in order. This is the source-line index convention every
    alignment path stores against.
    """
    return [orig_idx for orig_idx, line in enumerate(lrc_lines) if line["text"].strip()]


def _segments_to_input_tokens(
    segments: list[dict], line_indices: list[int]
) -> list[tuple[int, str]]:
    """
    Flatten segment text into (source_line_index, word) pairs in the same
    order whisperx.align() concatenates its output word_segments — segment by
    segment, left to right within each segment's text.
    """
    tokens: list[tuple[int, str]] = []
    for line_index, segment in zip(line_indices, segments):
        tokens.extend((line_index, word) for word in segment["text"].split())
    return tokens


def _flatten_output_words(result_segments: list[dict]) -> list[dict]:
    words: list[dict] = []
    for seg in result_segments:
        words.extend(seg.get("words", []))
    return words


def _without_repeated_endings(
    words: list[_Word], input_tokens: list[tuple[int, str]]
) -> list[_Word]:
    """
    Drop the punctuation WhisperX hands back twice.

    Its sentence splitter cuts "forever!?" after the "!", and the "?" comes
    back both on the end of the word and as a word of its own. A word that
    isn't the next one in the text, has no letters or digits, and is how the
    word before it ends is that repeat.
    """
    kept: list[_Word] = []
    for word in words:
        text = word.get("word", "").strip()
        position = len(kept)
        expected = input_tokens[position][1] if position < len(input_tokens) else None
        if (
            kept
            and text
            and text != expected
            and not any(char.isalnum() for char in text)
            and kept[-1].get("word", "").strip().endswith(text)
        ):
            continue
        kept.append(word)
    return kept


def _assign_line_indices(
    result_segments: list[dict],
    input_tokens: list[tuple[int, str]],
) -> list[AlignedWord] | None:
    """
    Pair WhisperX's flattened output words with the flattened input tokens
    positionally, taking the line index from the input side.

    Forced alignment aligns known text: apart from repeated punctuation
    (_without_repeated_endings), WhisperX never adds, drops, or reorders
    words, it only re-groups them into different output segments
    (splitting one input line into several sentences, or merging several back
    together — see whisperx/alignment.py's sentence-split + groupby). That
    makes position the only reliable key; `seg_idx` on the output side is
    not, since a single split shifts every line index after it.

    Compares word text while walking as a safety net. Returns None on the
    first mismatch (word count or text divergence) so the caller can fall
    back to the old segment-position behaviour rather than store a mapping
    that is wrong in some new way.
    """
    output_words = _without_repeated_endings(
        _flatten_output_words(result_segments), input_tokens
    )
    if len(output_words) != len(input_tokens):
        logger.warning(
            "Line-index token walk: %d output words vs %d input tokens, falling back",
            len(output_words),
            len(input_tokens),
        )
        return None

    aligned_words: list[AlignedWord] = []
    for position, (output_word, (line_index, input_token)) in enumerate(
        zip(output_words, input_tokens)
    ):
        output_text = output_word.get("word", "").strip()
        if output_text != input_token:
            logger.warning(
                "Line-index token walk: mismatch at position %d ('%s' vs '%s'), falling back",
                position,
                output_text,
                input_token,
            )
            return None

        word_start = output_word.get("start")
        word_end = output_word.get("end")
        if word_start is None or word_end is None:
            continue

        aligned_words.append(
            AlignedWord(
                word=output_text,
                start=round(float(word_start), 3),
                end=round(float(word_end), 3),
                score=round(float(output_word.get("score", 0.0)), 3),
                line_index=line_index,
            )
        )

    return aligned_words


def _assign_line_indices_by_segment_position(
    result_segments: list[dict], line_indices: list[int]
) -> list[AlignedWord]:
    """
    Legacy fallback: trust WhisperX's output segment position as the line
    index. Wrong whenever WhisperX splits or merges a segment — kept only so
    a token-walk mismatch cannot silently store a mapping worse than before
    this fix existed.
    """
    aligned_words: list[AlignedWord] = []
    for seg_idx, seg in enumerate(result_segments):
        line_index = line_indices[seg_idx] if seg_idx < len(line_indices) else seg_idx
        for w in seg.get("words", []):
            word_start = w.get("start")
            word_end = w.get("end")
            if word_start is None or word_end is None:
                continue
            aligned_words.append(
                AlignedWord(
                    word=w.get("word", "").strip(),
                    start=round(float(word_start), 3),
                    end=round(float(word_end), 3),
                    score=round(float(w.get("score", 0.0)), 3),
                    line_index=line_index,
                )
            )
    return aligned_words


def recompute_alignment_line_indices(
    words: list[AlignedWord],
    *,
    content: str,
) -> list[AlignedWord] | None:
    """
    Offline equivalent of _assign_line_indices: given an already-aligned word
    list (correct timings, maybe wrong line_index) and the synced LRC text,
    re-derive line_index from word position alone — no audio, no GPU, no
    re-running WhisperX.

    Works because the stored `words` array is already in the positional order
    WhisperX produced it in, which is the same order `_segments_to_input_tokens`
    reconstructs from the source text. Returns None if the token walk diverges
    (count or text mismatch) so the caller can skip the song rather than store
    a worse mapping.
    """
    lrc_lines = parse_lrc_lines(content)
    content_line_indices = _content_line_indices(lrc_lines)
    segments = [
        {"text": line["text"].strip()} for line in lrc_lines if line["text"].strip()
    ]

    input_tokens = _segments_to_input_tokens(segments, content_line_indices)
    words = _without_repeated_endings(words, input_tokens)
    if len(input_tokens) != len(words):
        return None

    recomputed: list[AlignedWord] = []
    for (line_index, input_token), word in zip(input_tokens, words):
        if word["word"].strip() != input_token:
            return None
        recomputed.append(
            AlignedWord(
                word=word["word"],
                start=word["start"],
                end=word["end"],
                score=word["score"],
                line_index=line_index,
            )
        )
    return recomputed


def _build_instrumental_intervals(
    aligned_words: list[AlignedWord],
    *,
    min_gap_seconds: float = _INSTR_MIN_GAP_SECONDS,
    lead_in_seconds: float = _INSTR_LEAD_IN_SECONDS,
) -> list[InstrumentalInterval]:
    """
    Derive instrumental windows from lyric-free gaps between aligned words.

    An intro is not a special case: the walk is seeded with a virtual word
    ending at 0.0s, so the gap before the first real word is just another gap
    judged by the same threshold as every gap between verses. This
    intentionally favors precision over recall — cues must be clearly long
    breaks so we avoid false positives from repeated tails, ad-libs, and
    missed low-register words.
    """
    if not aligned_words:
        return []

    sorted_words = sorted(aligned_words, key=lambda w: (w["start"], w["end"]))
    intervals: list[InstrumentalInterval] = []

    lead_word = AlignedWord(
        word="", start=0.0, end=0.0, score=1.0, line_index=sorted_words[0]["line_index"]
    )
    for current_word, next_word in zip([lead_word, *sorted_words], sorted_words):
        gap_start = current_word["end"]
        gap_end = next_word["start"]
        gap_duration = gap_end - gap_start

        # Ignore micro-pauses and pauses that stay within a single lyric line.
        if gap_duration < min_gap_seconds:
            continue
        if (
            current_word is not lead_word
            and next_word["line_index"] == current_word["line_index"]
        ):
            continue

        lead_in_start = max(gap_start, gap_end - lead_in_seconds)
        intervals.append(
            InstrumentalInterval(
                start=round(gap_start, 3),
                end=round(gap_end, 3),
                duration=round(gap_duration, 3),
                lead_in_start=round(lead_in_start, 3),
                next_line_index=next_word["line_index"],
                confidence=round(min(1.0, gap_duration / 8.0), 3),
                source="whisperx_gap",
            )
        )

    return intervals


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def align_lyrics_to_vocals(
    lrc_content: str,
    vocals_path: Path,
    language: str = "en",
    device: str = "auto",
    alignment_mode: str = "synced",
) -> AlignmentResult | None:
    """
    Align LRC lyrics to vocals audio using WhisperX forced alignment.

    Loads the wav2vec2 phoneme alignment model (downloaded on first use),
    constructs segments from the LRC lines, and runs forced alignment.
    Returns word-level timestamps with their originating line index.

    Returns None if alignment fails or produces no words.
    """
    lrc_lines = parse_lrc_lines(lrc_content)
    song_id = _song_id_from_vocals_path(vocals_path)
    if not lrc_lines:
        logger.warning("align_lyrics_to_vocals: no LRC lines found")
        log_lyrics_event(song_id, "lyrics_lrc_parse_empty")
        return None

    content_lines = [l for l in lrc_lines if l["text"].strip()]
    if not content_lines:
        logger.warning("align_lyrics_to_vocals: no non-blank LRC lines found")
        log_lyrics_event(song_id, "lyrics_lrc_content_empty")
        return None

    segments = _lrc_lines_to_segments(lrc_lines)
    content_line_indices = _content_line_indices(lrc_lines)
    return _align_segments(
        segments,
        _segments_to_input_tokens(segments, content_line_indices),
        vocals_path,
        language=language,
        device=device,
        alignment_mode=alignment_mode,
        line_count=len(content_lines),
        segment_line_indices=content_line_indices,
    )


class LineChunk(TypedDict):
    """A run of lyric lines sung within one stretch of the audio."""

    first_line: int
    last_line: int
    start: float
    end: float


def align_line_chunks(
    lines: list[str],
    chunks: list[LineChunk],
    vocals_path: Path,
    language: str = "en",
    device: str = "auto",
) -> AlignmentResult | None:
    """
    Force-align runs of lines, each run as one segment over its stretch.

    For lyrics whose line times are only known roughly: within a chunk,
    WhisperX finds where each line is sung rather than trusting a window per
    line. Words' line_index points into `lines`.
    """
    segments = []
    input_tokens: list[tuple[int, str]] = []
    for chunk in chunks:
        chunk_lines = range(chunk["first_line"], chunk["last_line"] + 1)
        segments.append(
            {
                "text": " ".join(lines[index].strip() for index in chunk_lines),
                "start": chunk["start"],
                "end": chunk["end"],
            }
        )
        input_tokens.extend(
            (index, word) for index in chunk_lines for word in lines[index].split()
        )
    if not segments:
        return None
    return _align_segments(
        segments,
        input_tokens,
        vocals_path,
        language=language,
        device=device,
        alignment_mode="chunked",
        line_count=len(lines),
        segment_line_indices=None,
    )


def load_sung_vocals_16k(vocals_path: Path, *, alignment_mode: str) -> np.ndarray:
    """The lead and backing vocals as WhisperX wants them: float32 mono at 16 kHz.

    Loaded once inside shared_alignment_inputs(). `alignment_mode` only labels
    the timing log.
    """
    song_id = _song_id_from_vocals_path(vocals_path)
    shared = _shared_inputs.get()
    audio_key = ("audio", str(vocals_path))
    if shared is not None and audio_key in shared:
        y_16k = shared[audio_key]
    else:
        # Load audio
        logger.info("Loading lead + backing vocals from %s", vocals_path.parent)
        audio_load_started_at = perf_counter()
        y, sr = load_sung_vocals(vocals_path)
        log_lyrics_event(
            song_id,
            "lyrics_audio_loaded",
            alignment_mode=alignment_mode,
            elapsed_ms=round((perf_counter() - audio_load_started_at) * 1000, 1),
            sample_rate=sr,
        )
        # WhisperX expects float32 numpy array at 16kHz
        import librosa

        resample_started_at = perf_counter()
        y_16k = librosa.resample(y, orig_sr=sr, target_sr=16000).astype(np.float32)
        log_lyrics_event(
            song_id,
            "lyrics_audio_resampled",
            alignment_mode=alignment_mode,
            elapsed_ms=round((perf_counter() - resample_started_at) * 1000, 1),
            sample_count=len(y_16k),
        )
        if shared is not None:
            shared[audio_key] = y_16k
    return y_16k


# The alignment model's output: one frame per 320 samples at 16 kHz.
_FRAME_SAMPLES = 320
FRAMES_PER_SECOND = 16000 / _FRAME_SAMPLES
# The song goes through the model in pieces, each with a little of its neighbours.
_PIECE_SAMPLES = 20 * 16000
_PIECE_EDGE_SAMPLES = 2 * 16000


@dataclass
class LetterScores:
    """How likely each letter is in each frame of the singing."""

    scores: np.ndarray  # log-probabilities, frames x labels
    labels: list[str]

    @property
    def blank(self) -> int:
        """The label for "no new letter here"."""
        return next(i for i, label in enumerate(self.labels) if label in _BLANK_LABELS)


_BLANK_LABELS = ("-", "[pad]", "<pad>")


def hear_letters(vocals_path: Path, device: str = "auto") -> LetterScores:
    """What the alignment model hears in the whole song, with no lyrics to go on.

    English only: the models for other languages answer in another form.
    """
    import torch
    import whisperx

    device = _resolve_alignment_device(device)
    audio = load_sung_vocals_16k(vocals_path, alignment_mode="hear_letters")
    on_gpu = _is_cuda_device(device)
    if on_gpu:
        begin_gpu_activity("lyrics-hear-letters")
    try:
        shared = _shared_inputs.get()
        key = ("model", "en", device)
        if shared is not None and key in shared:
            model, metadata = shared[key]
        else:
            model, metadata = whisperx.load_align_model(
                language_code="en", device=device
            )
            if shared is not None:
                shared[key] = (model, metadata)
        parts = []
        for start in range(0, len(audio), _PIECE_SAMPLES):
            left = min(start, _PIECE_EDGE_SAMPLES)
            piece = audio[start - left : start + _PIECE_SAMPLES + _PIECE_EDGE_SAMPLES]
            if len(piece) < 2 * 400:  # shorter than the model can take
                break
            with torch.inference_mode():
                output, _ = model(torch.from_numpy(piece.copy())[None].to(device))
            frames = torch.log_softmax(output[0], dim=-1).cpu().numpy()
            first = left // _FRAME_SAMPLES
            size = min(_PIECE_SAMPLES, len(audio) - start) // _FRAME_SAMPLES
            parts.append(frames[first : first + size])
    finally:
        if on_gpu:
            end_gpu_activity("lyrics-hear-letters")
    dictionary = metadata["dictionary"]
    return LetterScores(
        np.concatenate(parts), sorted(dictionary, key=lambda label: dictionary[label])
    )


def _align_segments(
    segments: list[dict],
    input_tokens: list[tuple[int, str]],
    vocals_path: Path,
    *,
    language: str,
    device: str,
    alignment_mode: str,
    line_count: int,
    segment_line_indices: list[int] | None,
) -> AlignmentResult | None:
    """Run WhisperX forced alignment on text segments and label each word's line.

    `segment_line_indices` (one line per segment) allows the legacy
    segment-position fallback when the token walk fails; without it, a failed
    walk returns None.
    """
    from datetime import datetime, timezone

    import whisperx

    device = _resolve_alignment_device(device)
    song_id = _song_id_from_vocals_path(vocals_path)

    shared = _shared_inputs.get()
    y_16k = load_sung_vocals_16k(vocals_path, alignment_mode=alignment_mode)

    if not segments:
        logger.warning("align_lyrics_to_vocals: no segments constructed")
        log_lyrics_event(
            song_id, "lyrics_segments_empty", alignment_mode=alignment_mode
        )
        return None

    logger.info(
        "Running forced alignment for %d segments (language=%s, device=%s)",
        len(segments),
        language,
        device,
    )

    activity_started = False
    model_load_started_at = perf_counter()
    try:
        if _is_cuda_device(device):
            begin_gpu_activity(f"lyrics-alignment:{language}")
            activity_started = True
        model_key = ("model", language, device)
        if shared is not None and model_key in shared:
            model_a, metadata = shared[model_key]
        else:
            model_a, metadata = whisperx.load_align_model(
                language_code=language, device=device
            )
            if shared is not None:
                shared[model_key] = (model_a, metadata)
            log_lyrics_event(
                song_id,
                "lyrics_model_loaded",
                alignment_mode=alignment_mode,
                elapsed_ms=round((perf_counter() - model_load_started_at) * 1000, 1),
                language=language,
                device=device,
            )
        align_started_at = perf_counter()
        result = whisperx.align(
            segments,
            model_a,
            metadata,
            y_16k,
            device,
            return_char_alignments=False,
        )
        log_lyrics_event(
            song_id,
            "lyrics_whisperx_align_finished",
            alignment_mode=alignment_mode,
            elapsed_ms=round((perf_counter() - align_started_at) * 1000, 1),
            segment_count=len(segments),
        )
    except Exception as e:
        # A full GPU isn't this song's fault: the task waits and tries again.
        if is_cuda_out_of_memory(e):
            raise
        logger.error("WhisperX alignment failed: %s", e, exc_info=True)
        log_lyrics_event(
            song_id, "lyrics_whisperx_align_failed", alignment_mode=alignment_mode
        )
        return None
    finally:
        if activity_started:
            end_gpu_activity(f"lyrics-alignment:{language}")

    # Flatten words from all segments, tagging each with its line index by
    # walking them positionally alongside the input tokens (see
    # _assign_line_indices) rather than trusting the output segment position,
    # which WhisperX's sentence-splitting can shift.
    result_segments = result.get("segments", [])
    aligned_words = _assign_line_indices(result_segments, input_tokens)
    if aligned_words is None and segment_line_indices is not None:
        aligned_words = _assign_line_indices_by_segment_position(
            result_segments, segment_line_indices
        )

    if not aligned_words:
        logger.warning("align_lyrics_to_vocals: alignment produced no words")
        log_lyrics_event(
            song_id, "lyrics_alignment_empty", alignment_mode=alignment_mode
        )
        return None

    logger.info(
        "Alignment complete: %d words across %d lines",
        len(aligned_words),
        line_count,
    )
    log_lyrics_event(
        song_id,
        "lyrics_alignment_words_ready",
        alignment_mode=alignment_mode,
        word_count=len(aligned_words),
        line_count=line_count,
    )

    mean_score = round(sum(w["score"] for w in aligned_words) / len(aligned_words), 3)
    instrumental_intervals = _build_instrumental_intervals(aligned_words)

    return AlignmentResult(
        words=aligned_words,
        instrumental_intervals=instrumental_intervals,
        language=language,
        aligned_at=datetime.now(timezone.utc).isoformat(),
        word_count=len(aligned_words),
        line_count=line_count,
        mean_score=mean_score,
    )
