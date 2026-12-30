@echo off
rem MiKTeX 本地编译样板（overleaf 模块）。用法：compile_miktex.cmd <引擎，如 xelatex 或 pdflatex> <主文件，如 main.tex>
rem   低优先级运行；-disable-installer 不自动下载缺的宏包；空壳宏包目录用 -include-directory 引入（MiKTeX 不认 TEXINPUTS）；
rem   跑三遍：第一遍写 aux，后两遍解引用和目录页码。
rem 由 shared_doc.py build 调用时，SHARED_DOC_STUBS 已经设好。登记方式：
rem   ops/module.py config overleaf compile_cmd="\"<项目根>/modules/overleaf/tools/compile_miktex.cmd\" xelatex main.tex"
rem 用了参考文献的，在第一遍后加一行 bibtex 或 biber（按文档用的）。
if "%SHARED_DOC_STUBS%"=="" set SHARED_DOC_STUBS=%~dp0
for /l %%i in (1,1,3) do (
  start "" /low /b /wait %1 -disable-installer -interaction=nonstopmode -halt-on-error -include-directory="%SHARED_DOC_STUBS%" %2 >nul
)
exit /b %errorlevel%
