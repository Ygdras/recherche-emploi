@echo off
chcp 65001 >nul
REM Prépare l'environnement Python (à lancer une seule fois)
where py >nul 2>nul || (echo Python n'est pas installé : https://www.python.org/downloads/ ^(cocher "Add python.exe to PATH"^) & pause & exit /b 1)
py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
echo.
echo Installation terminée. Lancez le programme avec lancer.bat ou F5 dans VS Code.
pause
