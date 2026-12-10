@echo off
rem Chay thu luoi 2x2 (so thuc, 160x120) tu cache khoi 10x10 da co cua Bang 3-14.
rem Dat file nay vao thu muc goc repo (cung cho voi scripts\ va configs\) roi chay.
rem Khong ghi de outputs_res hay outputs_hw. Ket qua o outputs_grid\2x2.
setlocal
set SRC=outputs_res\160x120
set OUT=outputs_grid\2x2

if not exist %SRC%\features (
  echo KHONG TIM THAY %SRC%\features. Kiem tra lai thu muc ket qua cua lan chay Bang 3-14.
  exit /b 1
)
if not exist %OUT% mkdir %OUT%
robocopy %SRC%\features %OUT%\features /E /NFL /NDL /NJH /NJS
if exist %SRC%\splits.json copy /Y %SRC%\splits.json %OUT%\ >nul

set S=project.output_dir=outputs_grid/2x2 features.descriptor=grid_flow features.grid_rows=2 features.grid_cols=2 features.grid_stats=basic features.grid_log_scale=0.5 features.grid_diff=false

python -X utf8 scripts\01_extract_features.py --config configs\hw.yaml --set %S% || exit /b 1
python -X utf8 scripts\02_train.py --config configs\hw.yaml --set %S% || exit /b 1
python -X utf8 scripts\03_evaluate.py --config configs\hw.yaml --set %S% || exit /b 1

python -X utf8 -c "import json;r=json.load(open(r'%OUT%\reports\eval_report.json',encoding='utf-8'));print('AUC tho      :',r.get('test_raw',{}).get('auc'));print('AUC lam muot :',r.get('test_smoothed',{}).get('auc'));print('Moc so sanh 4x4 so thuc (Bang 3-14): 0.7338')"
endlocal
