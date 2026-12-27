@echo off
rem Switch the command-center interface. Usage: double-click, or pass "original" / "round1" / "new".
rem Each UI is paired with its own fleet and ROS adapter.
setlocal EnableExtensions DisableDelayedExpansion
set "fleet=%~dp0..\RescueBot-HRI\fleet"
set "pick=%~1"
if defined pick goto apply
echo.
echo   1  Original interface and backend
echo   2  Round 1 interface (2D map)
echo   3  New interface (3D sand table)
echo.
choice /c 123 /n /m "Select 1, 2 or 3: "
if errorlevel 3 (set "pick=new") else if errorlevel 2 (set "pick=round1") else set "pick=original"
:apply
if /i not "%pick%"=="original" if /i not "%pick%"=="round1" if /i not "%pick%"=="new" (echo Unknown option: %pick%& exit /b 2)
"%~dp0..\runtime\speech\python.exe" -X utf8 -B "%~dp0switch.py" "%pick%"
set "ret=%errorlevel%"
if "%ret%"=="0" echo Interface is now: %pick%. Restart the system to use it.
if "%~1"=="" pause
exit /b %ret%
