@echo off
rem NIR variant (PBRT_NIR_1000: 395-1005 nm, 61 bands) of build_win_gpu_cu129.cmd. ISET GPU recipe (iset3d/docker/build/gpu/Dockerfile_gpu) on native Windows, changing only what
rem this laptop forces: sm_120 (RTX 5080, Blackwell) needs CUDA >= 12.8, so CUDA 12.9 instead of 12.4.
rem Same source (ISET/scienstanford pbrt-v4 @ db02147, unpatched), OptiX 8.0.0, MSVC v143 (VS 2022
rem 14.44 toolset, the one CUDA 12.9 supports). The CUDA 13.4 build lives in ..\pbrt-v4-win.
set VS=C:\Program Files\Microsoft Visual Studio\18\Community
set CM=%VS%\Common7\IDE\CommonExtensions\Microsoft\CMake
set CUDA129=C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v12.9
if not exist "%CUDA129%\bin\nvcc.exe" (echo CUDA 12.9 not found at %CUDA129% & exit /b 1)
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" -vcvars_ver=14.44 >nul || exit /b 1
set PATH=%CUDA129%\bin;%PATH%
set CUDA_PATH=%CUDA129%
"%CM%\CMake\bin\cmake.exe" -S "%~dp0." -B "%~dp0build_nir_devfilm" -G Ninja -Wno-dev ^
  -DCMAKE_MAKE_PROGRAM="%CM%\Ninja\ninja.exe" -DCMAKE_BUILD_TYPE=Release ^
  -DCMAKE_POLICY_VERSION_MINIMUM=3.5 ^
  -DCMAKE_CXX_FLAGS="/DWIN32 /D_WINDOWS /EHsc /DPBRT_NIR_1000" -DCMAKE_CUDA_FLAGS="-DPBRT_NIR_1000" ^
  -DCMAKE_CUDA_COMPILER="%CUDA129:\=/%/bin/nvcc.exe" ^
  -DCUDAToolkit_ROOT="%CUDA129:\=/%" ^
  -DPBRT_OPTIX7_PATH="C:/ProgramData/NVIDIA Corporation/OptiX SDK 8.0.0" ^
  -DPBRT_GPU_SHADER_MODEL=sm_120 ^
  -DGSL_ROOT_DIR="%USERPROFILE%/projects/vcpkg/installed/x64-windows-static-md" || exit /b 1
rem -j 8 of 24 threads: keeps the machine responsive (crash-safety rule)
"%CM%\Ninja\ninja.exe" -C "%~dp0build_nir_devfilm" -j 8 pbrt_exe
