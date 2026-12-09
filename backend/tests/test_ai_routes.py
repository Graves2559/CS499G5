from fastapi import FastAPI
from fastapi.testclient import TestClient

from AI.application.ModelCatalogService import ModelCatalogService
from AI.infrastructure.StaticModelCatalog import StaticModelCatalog
from AI.interface.AIRoutes import buildAIRouter


class FakeAuth:
    def username(self, token):
        return "reader" if token == "valid-session" else None


class FakeResult:
    def __init__(self, data):
        self.data = data

    def getData(self):
        return self.data


class FakeWorkflow:
    def execute_text(self, operation, text, output_entry_id, model_id, prompt):
        return FakeResult(f"definition for {text}")


def test_define_accepts_json_word_and_returns_definition():
    app = FastAPI()
    app.include_router(buildAIRouter(
        ModelCatalogService(StaticModelCatalog()),
        FakeWorkflow(),
        FakeAuth(),
        object(),
    ))

    with TestClient(app) as client:
        client.cookies.set("session", "valid-session")
        response = client.post("/api/ai/define", json={"word": "serendipity"})

    assert response.status_code == 200
    assert response.json() == {"definition": "definition for serendipity"}
