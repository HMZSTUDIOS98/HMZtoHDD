# HMZtoWindows Onedir + DLL Derleme Scripti (UAC + Logo + Lisans/EULA dahil)
pyinstaller `
  --noconfirm `
  --onedir `
  --contents-directory "." `
  --windowed `
  --uac-admin `
  --name "HMZtoHDD" `
  --icon "assets/logo.ico" `
  --add-data "assets;assets" `
  --add-data "EULA.txt;." `
  --add-data "LICENSE;." `
  --add-data "CHANGELOG.md;." `
  main.py
