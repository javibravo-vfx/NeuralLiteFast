DLSS 5 > Download dependencies installs the verified public video2dlssnr CLI here:
  engine\dlss5\video2dlssnr.exe
  engine\dlss5\nvngx.dll_dlssnr.dll
  engine\dlss5\video2dlssnr.LICENSE.txt

The proprietary NVIDIA Neural Rendering runtime is not bundled or downloaded:
  engine\dlss5\nvngx_dlssnr.dll
Use Import NVIDIA DLL in the Engine section to select a compatible local copy
(on RTX 20/30/40, the Ada-patched build).
Existing files are never overwritten. Test engine validates actual GPU compatibility.

NVIDIA driver 616.56 or newer.
