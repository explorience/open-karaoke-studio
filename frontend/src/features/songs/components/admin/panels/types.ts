import { Song } from "@/types/Song";
import type {
  FingerprintCandidate,
  MusicBrainzRecording,
  ReplacementValidationResponse,
} from "@/types/api.gen";

export type { FingerprintCandidate };

export interface ReplacePanelProps {
  song: Song;
  onDone: () => void;
}

export type ValidationResult = ReplacementValidationResponse;

export type MusicBrainzResult = MusicBrainzRecording;
