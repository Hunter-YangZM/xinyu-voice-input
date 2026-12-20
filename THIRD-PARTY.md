# Third-party components and licenses

This project (Xinyu Voice Input) is released under the **MIT License** (see [LICENSE](LICENSE)).
The release package bundles the following third-party components. Each keeps its own license; please comply with them when redistributing or modifying.

| Component | Purpose | License |
|---|---|---|
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (k2-fsa) | Offline speech inference framework | Apache-2.0 |
| [SenseVoice-Small](https://github.com/FunAudioLLM/SenseVoice) (Alibaba FunAudioLLM) | Speech recognition model weights (`model.onnx`, fp32) | Weights are distributed under the **FunASR Model Open Source License Agreement v1.1** (<https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE>) — commercial use is permitted, but attribution and the model name must be retained (section 2.2). The repo code is MIT. Read the upstream model card before use |
| [Silero VAD](https://github.com/snakers4/silero-vad) (`silero_vad.onnx`) | Voice activity detection (long-audio segmentation) | MIT |
| Python 3.12 runtime (bundled) | Runtime environment | PSF License |
| numpy | Array computing | BSD-3-Clause |
| sounddevice / cffi / soundfile | Audio capture and file I/O | MIT / MIT / BSD-3-Clause |
| NVIDIA CUDA libraries (cublas / cudnn / cufft …, inside the GPU build) | GPU acceleration | NVIDIA license (files redistributed with the CUDA toolkit under its EULA) |

Note: the author (Hunter-YangZM) does not own the copyright of the third-party components above. The MIT license of this repository covers only this repository's own code and documentation.
