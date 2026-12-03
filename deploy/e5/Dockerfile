ARG HUB_API_IMAGE
FROM ${HUB_API_IMAGE}
WORKDIR /srv/e5
COPY --chmod=0444 server.py .
RUN pip install --no-cache-dir onnxruntime==1.23.2 tokenizers==0.22.2 numpy==2.2.6
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
USER 65532:65532
RUN test -r /srv/e5/server.py
EXPOSE 8080
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
