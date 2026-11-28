# 來源與權利紀錄

## 爬蟲

foi_ods_crawler.py、foi_ods_scope.py、organize_foi_pdfs.py與根目錄tests，來源為使用者既有本機工作區。原爬蟲目錄沒有Git版本庫，因此以匯入時SHA-256記錄檔案基線，不虛構來源commit。

## 規則引擎

來源：[yanyan0112/foi_screening](https://github.com/yanyan0112/foi_screening)。原作者的程式與文件保留來源歸屬，不聲稱由接管者從零開發。

- 本機來源分支：codex/annotation-replay。
- 本機來源HEAD：5f85544aed175f4134822fa7e43cf31ca839a0b5。
- 匯入包含其後尚未提交的五碼修正，不等於該commit的純淨內容。
- 先前審查記錄的遠端main為b6b1d2289e300e1f09e0215ee4a11c5cfa69b33d；僅為歷史參考，不宣稱此次重新查核遠端最新版本。

匯入檔案清單與雜湊見[import-manifest.json](reference/import-manifest.json)。screening/docs/legal_basis.md與known_issues.md是繼承的背景文件，可能包含超出本次五碼的歷史範圍，不代表新API承諾。

檢查本機來源未見LICENSE；本次沒有替上游程式補上MIT或其他開源授權。新repo先採私有供接管，未宣稱已取得公開再散布或重新授權的權利。

## 未帶入內容

未複製來源.git、虛擬環境、快取、原始PDF、真實標註資料、雲端備份、個人設定與憑證。設計文件依新repo目錄調整引用；來源工作區保持不變。
