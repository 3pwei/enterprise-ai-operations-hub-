# Private multilingual E5 endpoint

Build with `docker build --build-arg HUB_API_IMAGE=<local Hub API image> -t hub-e5:local deploy/e5`. Start one worker on a dedicated Docker network shared with the Hub API. Leave the port unpublished, mount the verified model and tokenizer files under `/model` read-only and set CPU and RAM limits. The process runs as UID 65532 and needs read access to both files.

The endpoint accepts `intfloat/multilingual-e5-small` and returns normalized 384-dimensional float vectors. The Hub supplies the E5 query and passage prefixes. Keep the same model files and tokenizer for indexing and serving. Overlapping requests return 503 so the Hub can use its existing keyword fallback.

From the private network, run `python deploy/e5/smoke.py http://<private-host>:8080/v1` to validate the endpoint with real vectors. See the [RAG guide](../../docs/rag.md) for indexing and activation.
