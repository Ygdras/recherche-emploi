@echo off
chcp 65001 >nul
REM Fabrique dist\RechercheEmploi.exe (un seul fichier, sans console)
call .venv\Scripts\activate.bat
set PROFIL=
if exist rechercheemploi\profil_initial.json set PROFIL=--add-data "rechercheemploi\profil_initial.json;rechercheemploi"
pyinstaller --noconfirm --onefile --windowed --name RechercheEmploi --collect-submodules anthropic --hidden-import PIL._tkinter_finder --add-data "rechercheemploi\pertinence.json;rechercheemploi" %PROFIL% lancer.py
echo.
echo L'exécutable est dans le dossier dist\
pause
