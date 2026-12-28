# Backend Dockerfile for Open Karaoke Studio
# Supports FastAPI Backend and background worker

FROM python:3.13-slim

# Install system dependencies for audio processing and PyTorch
RUN apt-get update && apt-get install -y \
    ffmpeg \
    libsndfile1 \
    git \
    curl \
    gcc \
    g++ \
    python3-dev \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend

# Versions come from requirements.lock, so every build installs the same packages.
# torch and torchaudio are pinned here instead: they come from PyTorch's own index.
# This layer gets cached and won't rebuild when the requirements change.
RUN pip install --no-cache-dir \
    torch==2.8.0 torchaudio==2.8.0 \
    --index-url https://download.pytorch.org/whl/cu128

# The ML stack (WhisperX, Demucs, audio-separator, ...) in a layer of its own, so a
# change to requirements.txt doesn't reinstall it. A change to requirements-ml.txt
# or requirements.lock reruns this.
COPY requirements-ml.txt requirements.lock ./
RUN pip install --no-cache-dir -r requirements-ml.txt -c requirements.lock

# Everything else is small and quick to reinstall. Test and lint tools
# (requirements-dev.txt) stay out of the image.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt -c requirements.lock

# Copy backend code
COPY . .

# Set Python path
ENV PYTHONPATH=/app/backend

# Environment variables for PyTorch/CUDA compatibility
# (not max_split_size_mb: it makes PyTorch 2.8 segfault, see run_worker.sh)
ENV PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
ENV OMP_NUM_THREADS=1

# Add entrypoint script
COPY entrypoint.sh /app/backend/entrypoint.sh
RUN chmod +x /app/backend/entrypoint.sh

ENTRYPOINT ["/app/backend/entrypoint.sh"]

# Run the FastAPI server by default
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5123"]
