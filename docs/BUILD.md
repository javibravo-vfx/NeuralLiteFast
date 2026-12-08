# Build from source

Python 3.10+ on Windows.

- `run.bat` — creates `.venv` on first run, installs `requirements.txt` and starts the app.
- `build.bat` — builds the portable app with PyInstaller into `dist\NeuralLiteFast\`.

## Tests

```
python tests/test_core.py
python tests/test_relight.py
python tests/test_dependencies.py
python tests/test_layout.py
```

`tests/fake_engine.py` mimics the video2dlssnr CLI to check the color round trip, file naming,
layers and mix. The relighting tests use a fake model-output contract and only validate EXR I/O,
not image quality.

## Releases

GitHub Actions runs the tests, builds the exe on every push to `main` and publishes the release
`v<version>` from `nlf/__init__.py` as `NeuralLiteFast-v<version>-win64.zip`.
Versions with `-beta` are published as pre-releases, which the in-app updater skips.
To ship, bump `__version__` and push.

## Credits

- Inter font (SIL Open Font License 1.1) — `assets/fonts/`.
- [video2dlssnr](https://github.com/DaniilSokolyuk/video2dlssnr) by Daniil Sokolyuk.
- [UniRelight](https://github.com/nv-tlabs/UniRelight) by NVIDIA Toronto AI Lab (non-commercial license).
