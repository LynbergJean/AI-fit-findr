# FitFindr in a container. Build and run:
#   docker build -t fitfindr .
#   docker run -p 7860:7860 --env-file .env fitfindr
# GEMINI_API_KEY and PINECONE_API_KEY come from the environment at run time,
# never from the image.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/opt/hf \
    GRADIO_SERVER_NAME=0.0.0.0 \
    GRADIO_SERVER_PORT=7860 \
    GRADIO_ANALYTICS_ENABLED=False

WORKDIR /app

# The CPU build of PyTorch: the search model is small and the GPU build is several GB
RUN pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu

# The versions the tests ran with
RUN pip install \
    gradio==6.34.0 \
    sentence-transformers==6.3.0 \
    transformers==5.27.1 \
    pinecone==11.1.0 \
    google-generativeai==0.8.6 \
    pillow==13.0.0 \
    python-dotenv==1.0.1

# Download the search model now, so starting the app doesn't
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

COPY . .

RUN useradd --create-home --uid 10001 fitfindr
USER fitfindr

EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7860/', timeout=4)"

CMD ["python", "app.py"]
