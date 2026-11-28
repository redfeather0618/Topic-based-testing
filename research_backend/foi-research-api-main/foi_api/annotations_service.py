"""所有圖表與案件清單共用同一篩選，不執行推論。"""
from collections import Counter
from .annotations_models import CODES, CaseItem
from .models import ApiError

class AnnotationService:
    def __init__(self, store):
        self.store = store

    def selection(self, filters):
        if filters.r_code is not None and filters.r_code not in CODES:
            raise ApiError(422, "unsupported_r_code", "目前僅支援 R03、R04、R05、R07、R08")
        data = self.store.load(filters.dataset_version)
        def matches(c):
            return (
                (filters.cohort == "all" or c["annotation_status"]=="已完成") and
                (filters.cohort != "reviewed" or c["review_status"]=="已完成") and
                (filters.case_number_year is None or c["case_number_year"]==filters.case_number_year) and
                (filters.document_type is None or c["document_type"]==filters.document_type) and
                (filters.dispute_category is None or c["dispute_category"]==filters.dispute_category) and
                (filters.r_code is None or c["supported_r_labels"][filters.r_code]=="YES"))
        selected = [c for c in data["cases"] if matches(c)]
        m = data["manifest"]
        envelope = {k:m[k] for k in ("dataset_version","source_captured_at","imported_at","excluded_count")}
        envelope.update(filters={k:v for k,v in filters.model_dump().items() if k not in ("page","page_size","group_by")},
                        count_unit="case_id", supported_r_codes=list(CODES), coverage="partial",
                        eligible_count=len(selected), excluded_count_scope="dataset")
        return data, selected, envelope

    def current(self):
        from .annotations_models import AnnotationFilters
        data, rows, env = self.selection(AnnotationFilters(cohort="all"))
        m = data["manifest"]
        return {**env, **{k:m[k] for k in ("source_row_count","valid_case_count","cohort_counts","quality_issue_counts")},
                "available_filters":{k:sorted({c[k] for c in rows if c[k] is not None})
                                     for k in ("case_number_year","document_type","dispute_category")}}

    def overview(self, filters):
        _, rows, env = self.selection(filters)
        return {**env, "unique_document_count":len({c["annotation_document_id"] for c in rows}),
                "supported_rule_positive_case_count":sum(bool(c["supported_positive_r_codes"]) for c in rows),
                **{k+"_counts":dict(Counter(c[k] or "unknown" for c in rows))
                   for k in ("annotation_status","review_status","case_result")}}

    def r_codes(self, filters):
        _, rows, env = self.selection(filters)
        result = []
        for code in CODES:
            labels = Counter(c["supported_r_labels"][code] for c in rows)
            positive = [c for c in rows if c["supported_r_labels"][code]=="YES"]
            valid = [c for c in positive if c["details"][code]["status"]=="valid"]
            known = labels["YES"]+labels["NO"]
            result.append(dict(r_code=code, yes_count=labels["YES"], no_count=labels["NO"],
                unclear_count=labels["UNCLEAR"], missing_count=labels[None], eligible_case_count=len(rows),
                known_label_count=known, yes_share_all=labels["YES"]/len(rows) if rows else None,
                yes_share_known=labels["YES"]/known if known else None,
                positive_detail_count=len(valid), evidence_present_count=sum(bool(c["details"][code]["evidence"]) for c in positive),
                detail_reviewed_count=sum(c["annotation_status"]==c["review_status"]=="已完成" and
                    c["details"][code]["annotation_status"]==c["details"][code]["review_status"]=="已完成" for c in valid),
                review_status_unknown_count=sum(c["details"][code]["review_status"]=="unknown" for c in positive)))
        return {**env, "items":result}

    def categories(self, filters, group_by):
        if group_by not in ("dispute_category","document_type"):
            raise ApiError(422, "invalid_request", "不支援此分組欄位")
        _, rows, env = self.selection(filters)
        counts = Counter(c[group_by] for c in rows)
        return {**env, "group_by":group_by,
                "items":[{"category":k,"count":v,"share":v/len(rows)} for k,v in
                         sorted(counts.items(), key=lambda kv:(kv[0] is None,kv[0] or ""))]}

    def cases(self, filters):
        _, rows, env = self.selection(filters)
        page, size = getattr(filters,"page",1), getattr(filters,"page_size",20)
        return {**env, "items":[CaseItem.model_validate(c).model_dump() for c in rows[(page-1)*size:page*size]],
                "total":len(rows), "page":page, "page_size":size}

    def case(self, case_id, filters):
        _, rows, env = self.selection(filters)
        for row in rows:
            if row["case_id"]==case_id:
                return {**env, "item":row}
        raise ApiError(404, "annotation_case_not_found", "此版本與篩選條件下找不到案件")
