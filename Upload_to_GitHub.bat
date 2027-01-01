@echo off
setlocal
set "REPO=https://github.com/Pinwheel-9/ASMR-Binaural-Editor-Android.git"
set "DIR=%USERPROFILE%\ASMR-Android-repo"
set "ZIP="
for /f "delims=" %%F in ('dir /b /a-d /o-d "%USERPROFILE%\Downloads\ASMR-Android-project*.zip" 2^>nul') do if not defined ZIP set "ZIP=%USERPROFILE%\Downloads\%%F"
if not defined ZIP echo No ASMR-Android-project zip in Downloads.& goto end
where git >nul 2>nul || (echo Install Git first: https://git-scm.com/download/win& goto end)
if not exist "%DIR%\.git" git clone -c core.autocrlf=false "%REPO%" "%DIR%" || goto fail
cd /d "%DIR%" || goto fail
git pull --ff-only || goto fail
echo Using %ZIP%
set "STRIP="
"%SystemRoot%\System32\tar.exe" -tf "%ZIP%" | findstr /b /c:"ASMR-Android-project/" >nul && set "STRIP=--strip-components=1"
"%SystemRoot%\System32\tar.exe" -xf "%ZIP%" -C "%DIR%" %STRIP% || goto fail
git config user.name >nul || git config user.name "Pinwheel-9"
git config user.email >nul || git config user.email "Pinwheel-9@users.noreply.github.com"
git add -A
git diff --cached --quiet && goto push
git commit -m "Update Android project" || goto fail
:push
git push origin HEAD || goto fail
echo Done. Check the Actions tab on GitHub.
goto end
:fail
echo FAILED. Copy the messages above and send them to Claude.
:end
pause
