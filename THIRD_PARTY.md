# Work by others

Only the sound is part of this repo. The setup downloads models and packages from their own sources.

| What | License | In this repo? | Please note |
| --- | --- | --- | --- |
| Sound `static/sound`: Salamander Grand Piano by Alexander Holm, shortened MP3 version from [Tonejs/audio](https://github.com/Tonejs/audio) | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | yes, unchanged | attribution |
| Finding notes: [Transkun 2.0.1](https://github.com/Yujia-Yan/Transkun) by Yujia Yan | MIT | no | The model was trained on [MAESTRO](https://magenta.tensorflow.org/datasets/maestro), among others. That dataset is licensed under CC BY-NC-SA 4.0, so non-commercial use only. |
| Finger numbers: [lumikey/piano-fingering-model](https://github.com/lumikey/piano-fingering-model), revision `e03c0da` | MIT according to `js/package.json`, there is no license file | no | Trained on the PIG dataset, among others, which is released for academic research. |
| [PyTorch](https://github.com/pytorch/pytorch), [FastAPI](https://github.com/fastapi/fastapi), [Uvicorn](https://github.com/encode/uvicorn), [NumPy](https://github.com/numpy/numpy), [SciPy](https://github.com/scipy/scipy), [pretty_midi](https://github.com/craffel/pretty-midi), [mir_eval](https://github.com/mir-evaluation/mir_eval) and others from `requirements.txt` | open source licenses, see each package | no | |
| FFmpeg via [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | FFmpeg: GPL or LGPL depending on the build | no | |

Whether the terms of training data also apply to a finished model is not legally settled. If you want to use this project commercially, clarify or replace both models first.

`demo.mid` and `test.webm` were made for this project and have the same license as the code. `test.webm` was created with the sound named above.
