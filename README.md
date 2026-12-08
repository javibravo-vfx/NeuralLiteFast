# Neural Lite Fast

Aplica **DLSS 5 Neural Rendering** a secuencias **EXR** (renders o plates) y devuelve EXR lineal.

> Herramienta experimental e independiente. No es un producto de NVIDIA. Usa un runtime de la
> comunidad (`nvngx_dlssnr.dll`, no incluido) a través de
> [video2dlssnr](https://github.com/DaniilSokolyuk/video2dlssnr).

## Cómo funciona

```
EXR (lineal / ACEScg / AP0)
  └─ capa beauty → Rec.709 lineal → exposición → hombro reversible → sRGB → PNG 16 bit
        └─ video2dlssnr.exe  (DLSS 5 NR, pasadas encadenadas)
              └─ PNG 16 bit → inversa exacta → espacio original
                    └─ modo Delta: original + (DLSS − ida y vuelta)  → mezcla → EXR
```

- **Hombro reversible:** por debajo de la rodilla no se toca nada. Arriba comprime con una curva
  que tiene inversa exacta y rango infinito, para que las altas luces vuelvan al EXR.
- **Modo Delta** (default): solo suma lo que cambió DLSS 5. Los píxeles que el modelo no tocó
  quedan iguales al original, incluidos valores fuera de gamut o negativos.
- **Alpha y AOVs:** el alpha original se conserva. Las otras capas (Z, diffuse, crypto, etc.)
  se copian tal cual si dejás activado *Conservar las otras capas*.
- **Mezcla:** se aplica en lineal, en vivo en el visor, sin volver a correr el motor.

## Instalación

1. Python 3.10+ instalado. Doble click en `run.bat`: la primera vez crea `.venv` e instala todo.
2. Bajá **video2dlssnr** y poné su `.exe` (con los archivos que trae) en `engine\`.
3. Poné `nvngx_dlssnr.dll` en `engine\`. **En la 4090 usá la build parcheada para Ada**
   (310.8.0). El CLI además reporta la GPU como RTX 50 (*Arch spoof*, activado por default).
4. Driver NVIDIA **616.56** o más nuevo.
5. En la app: **Motor → Probar motor**. Tiene que aparecer la feature NR creada.

Para generar un `.exe` portable: `build.bat` (PyInstaller). Queda en `dist\NeuralLiteFast\`.

## Uso

1. Arrastrá una carpeta o EXRs a la ventana (o usá *Abrir carpeta*).
2. Elegí la **capa beauty** y el **espacio de entrada** (ACEScg para renders ACES).
3. Ajustá **exposición** para que la imagen se vea bien en el visor: DLSS 5 trabaja sobre lo
   que ve, como el frame final de un juego.
4. **P** = preview del frame actual. Cortina A/B: arrastrá la línea o usá click derecho.
   Rueda = zoom, arrastrar = pan, doble click o **F** = encuadrar, **1** = 100%, ← → = frames.
5. Tocá los parámetros de DLSS 5 (estilo, intensidad, structure, tone, detalle, color, skin,
   auto mask, pasadas) y volvé a apretar **P**.
6. **Procesar secuencia**. Por default corre toda la secuencia en una sola sesión del motor. Si
   tu versión de video2dlssnr no procesa carpetas, activá *Una llamada por frame*.

## Limitaciones de esta versión

- El motor actual estima los motion vectors con optical flow. Todavía no usa tus AOVs de
  **Z / motion vectors**. Para la v2 está pensado llamar a NGX directo y pasárselos.
- Solo se procesa la primera *part* de EXRs multipart. Las otras se ignoran.
- Sin upscale (escala 1:1).
- Para trabajos de cliente, ojo: el runtime es código de NVIDIA filtrado y modificado.

## Tests

```
python tests/test_core.py
```

Usan `tests/fake_engine.py`, que simula la misma CLI, para validar la ida y vuelta de color,
los nombres de archivo, las capas y la mezcla.
