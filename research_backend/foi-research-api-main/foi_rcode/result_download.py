"""從同一唯讀快照產生CSV，不覆寫後端匯出檔。"""
import csv
import io
from fastapi.responses import Response
from .csv_export import HEADERS, FIELDS, case_rows


def download(snapshot,rows,*,review=False,filters=None):
    stream=io.StringIO(newline='');writer=csv.writer(stream);writer.writerow(HEADERS)
    count = 0
    for row in rows:
        aliases = [alias.model_dump() for alias in row.item.case_aliases]
        for exported in case_rows(row.csv_row, aliases, case_number=getattr(filters,'case_number',None),
                                  case_year=getattr(filters,'case_year',None)):
            writer.writerow([exported.get(field,'') for field in FIELDS])
            count += 1
    name='review.csv' if review else 'main.csv'
    return Response(stream.getvalue().encode('utf-8-sig'),media_type='text/csv; charset=utf-8',headers={
        'Content-Disposition':f'attachment; filename="{name}"','Cache-Control':'no-store',
        'X-Snapshot-Id':snapshot.identifier,'X-Classification-Version':snapshot.version,'X-Result-Count':str(count)})
