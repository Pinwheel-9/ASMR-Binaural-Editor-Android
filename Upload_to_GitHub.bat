@echo off
setlocal
set "REPO=https://github.com/Pinwheel-9/ASMR-Binaural-Editor-Android.git"
set "DIR=%USERPROFILE%\ASMR-Android-repo"
set "SRC=%~dp0."
if not exist "%SRC%\android-engine\app\build.gradle" echo Put this file in the project folder, next to android-engine.& goto end
where git >nul 2>nul || (echo Install Git first: https://git-scm.com/download/win& goto end)
if not exist "%DIR%\.git" git clone -c core.autocrlf=false "%REPO%" "%DIR%" || goto fail
cd /d "%DIR%" || goto fail
git pull --ff-only || goto fail
echo Using "%SRC%"
robocopy "%SRC%" "%DIR%" /e /is /r:1 /w:1 /xd .git .gradle build __pycache__ /xf *.zip *.apk *.jks *.keystore local.properties /njh /njs /ndl /nfl /np >nul
if errorlevel 8 goto fail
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
