@echo off
REM Builds a single OEMDocHub.exe into dist\ (no Python needed to run it)
cd /d "%~dp0"
python -m pip install --quiet -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name OEMDocHub ^
    --collect-data customtkinter --collect-data docxtpl --collect-data docx ^
    --icon "%~dp0resources\icons\app.ico" ^
    --add-data "%~dp0resources;resources" ^
    --hidden-import app.features.document_finder.oem_search_app ^
    --hidden-import xlrd ^
    --distpath dist --workpath build --specpath build ^
    main.py
echo.
echo Done: dist\OEMDocHub.exe
pause
