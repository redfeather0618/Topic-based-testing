from foi_rcode.integration import analysis_identity

def test_pdf_primary_and_missing_not_invented():
 assert analysis_identity(['115-1939'])['analysis_case_number']=='115-1939'
 assert analysis_identity([])['analysis_case_number'] is None
 assert analysis_identity(['115-1','115-2'])['analysis_case_number'] is None
 assert analysis_identity(['115-1','115-2'])['analysis_case_numbers']==['115-1','115-2']
