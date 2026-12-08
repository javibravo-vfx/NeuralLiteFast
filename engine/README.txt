One folder per tab, so nothing gets mixed:

  engine\dlss5\        DLSS 5 engine (video2dlssnr + NVIDIA runtime)
  engine\relighting\   Relighting notes (the UniRelight runtime itself lives inside WSL)

Each folder has its own README.txt. App updates never touch engine\.
Files from older versions that sat directly in engine\ are moved to engine\dlss5\ on startup.
