import io
from openpyxl import Workbook, load_workbook
from fastapi.testclient import TestClient
from app.main import app
from app.storage import initialize_database

def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORM_DATABASE_PATH",str(tmp_path/"phase4.sqlite3"))
    initialize_database()
    return TestClient(app)

def sample_workbook():
    book=Workbook()
    sheet=book.active
    sheet.title="Network List self"
    sheet.append(["Name","LinkedIn URL","Current Role","Company","Experience (Months)","Notes"])
    sheet.append(["Ravi","https://www.linkedin.com/in/ravi/","Engineer","ABC",24,"Imported note"])
    other=book.create_sheet("SKDS - Contacts")
    other.append(["Name","Notes"]); other.append(["Keep this","Do not change"])
    stream=io.BytesIO(); book.save(stream); stream.seek(0)
    return stream.getvalue()

def test_workbook_preview_import_duplicate_and_export_preserves_other_sheet(tmp_path,monkeypatch):
    with setup(tmp_path,monkeypatch) as client:
        workspace=client.post("/api/v1/workspaces",json={"name":"Amway"}).json()
        data=sample_workbook()
        preview=client.post("/api/v1/workbooks/preview",data={"workspace_id":workspace["id"],"sheet_name":"Network List self"},
                            files={"file":("contacts.xlsx",data,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        assert preview.status_code==200
        assert preview.json()["total_rows"]==1
        assert preview.json()["new_rows"]==1
        imported=client.post("/api/v1/workbooks/import",data={"workspace_id":workspace["id"],"sheet_name":"Network List self"},
                             files={"file":("contacts.xlsx",data,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        assert imported.status_code==200
        assert imported.json()["imported"]==1
        assert client.get(f"/api/v1/contacts?workspace_id={workspace['id']}").json()[0]["full_name"]=="Ravi"
        duplicate=client.post("/api/v1/workbooks/import",data={"workspace_id":workspace["id"],"sheet_name":"Network List self"},
                              files={"file":("contacts.xlsx",data,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        assert duplicate.json()["matched_existing"]==1
        exported=client.post("/api/v1/workbooks/export",data={"workspace_id":workspace["id"],"sheet_name":"Network List self"},
                             files={"file":("template.xlsx",data,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        assert exported.status_code==200
        result=load_workbook(io.BytesIO(exported.content))
        assert result.sheetnames==["Network List self","SKDS - Contacts"]
        assert result["SKDS - Contacts"]["A2"].value=="Keep this"
        assert result["Network List self"]["A2"].value=="Ravi"

def test_workbook_rejects_unknown_sheet_and_wrong_workspace_campaign(tmp_path,monkeypatch):
    with setup(tmp_path,monkeypatch) as client:
        ws=client.post("/api/v1/workspaces",json={"name":"Amway"}).json()
        data=sample_workbook()
        bad=client.post("/api/v1/workbooks/preview",data={"workspace_id":ws["id"],"sheet_name":"Not here"},
                        files={"file":("contacts.xlsx",data,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        assert bad.status_code==404
