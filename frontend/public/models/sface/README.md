# SFace - the second face recognition model

`sface.onnx` is `face_recognition_sface_2021dec.onnx` from the OpenCV Zoo (`models/face_recognition_sface`), unchanged.
Licence: Apache-2.0 (see `LICENSE`). Contributed upstream by Yaoyao Zhong; ONNX conversion by Chengrui Wang.

SHA-256: `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79` (checked by `lib/faceApi/onnx/sfaceModel.test.ts`)

Why: a punch must be accepted by face-api.js AND by this model (backend `services_face_shadow.py`, "Agreement").
Input: 112x112 aligned face, RGB, raw 0-255. Output: 128 numbers.

Off until all three are set:

- frontend build: `NEXT_PUBLIC_FACE_SHADOW_MODEL_MANIFEST=/models/sface/manifest.json`
- backend: `FACE_SHADOW_MODEL_VERSION=sface-2021dec` (must equal `version` in `manifest.json`)
- backend: `FACE_SHADOW_AGREE_DISTANCE=1.05`

While old mobile app versions are in use, also set `FACE_SHADOW_ALLOW_MISSING=True` (they cannot send this model's result).
Remove it once `manage.py face_shadow_status` shows almost no mobile punches without a result.

Never replace the file under the same version: stored references would no longer be comparable.
These files are cached by browsers for 30 days, so a new model needs a new folder too.
