FROM rust:1.85.1-bookworm AS build
WORKDIR /src
COPY hosted/pinned/Cargo.toml native/Cargo.lock ./native/
COPY native/src/bin/gm-scene.rs ./native/src/bin/
COPY native/src/gm_deliberation.rs native/src/gm_procedures.rs native/src/gm_settlement.rs native/src/gm_witness.rs ./native/src/
RUN printf 'fn main() {}\n' > native/src/main.rs
COPY hosted/engine.sha256 /tmp/engine.sha256
RUN sha256sum --check /tmp/engine.sha256 && cargo build --release --locked --manifest-path native/Cargo.toml --bin gm-scene && strip native/target/release/gm-scene

FROM python:3.12-slim-bookworm
RUN pip install --no-cache-dir mcp==1.25.0 uvicorn==0.40.0
WORKDIR /service
COPY --from=build /src/native/target/release/gm-scene /service/gm-scene
COPY hosted/scene_service.py /service/scene_service.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 65534:65534
CMD ["python","/service/scene_service.py"]
