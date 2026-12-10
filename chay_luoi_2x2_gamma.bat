@echo off
rem Chay lai luoi 2x2 voi gamma = 2/12 = 0.1667 (tuong duong 2/48 cua luoi 4x4).
rem Dung cache da trich o lan truoc, chi huan luyen va danh gia lai.
rem Dat file nay vao thu muc goc repo (cung cho voi scripts\ va configs\) roi chay.
setlocal
set OUT=outputs_grid\2x2

if not exist %OUT%\features (
  echo KHONG TIM THAY %OUT%\features. Hay chay chay_luoi_2x2.bat truoc.
  exit /b 1
)
rem giu lai ket qua gamma 0.042 cua lan truoc
if exist %OUT%\reports\eval_report.json copy /Y %OUT%\reports\eval_report.json %OUT%\reports\eval_report_gamma0042.json >nul

set S=project.output_dir=outputs_grid/2x2 features.descriptor=grid_flow features.grid_rows=2 features.grid_cols=2 features.grid_stats=basic features.grid_log_scale=0.5 features.grid_diff=false model.gamma=0.1667

python -X utf8 scripts\02_train.py --config configs\hw.yaml --set %S% || exit /b 1
python -X utf8 scripts\03_evaluate.py --config configs\hw.yaml --set %S% || exit /b 1

python -X utf8 -c "import json;r=json.load(open(r'%OUT%\reports\eval_report.json',encoding='utf-8'));print('gamma 0.1667  AUC tho      :',r['test_raw']['auc']);print('gamma 0.1667  AUC lam muot :',r['test_smoothed']['auc']);print('gamma 0.042   AUC lam muot : 0.5826 (lan truoc)');print('Moc 4x4 so thuc (Bang 3-14): 0.7338')"
endlocal
