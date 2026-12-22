from pathlib import Path


def _login(client, username):
    return client.post(
        "/api/auth/login",
        json={"username": username, "password": "test-password"},
    )


def test_analyst_can_download_only_the_available_synthetic_samples(client, app):
    samples = {
        "miranova_synthetic_survey_2027_formatted.pdf": b"%PDF-1.4 synthetic",
        "miranova_synthetic_survey_2027_scenarios.docx": b"synthetic docx",
        "miranova_synthetic_survey_2027_scenarios.xlsx": b"synthetic xlsx",
    }
    upload_folder = Path(app.config["UPLOAD_FOLDER"])
    upload_folder.mkdir(parents=True, exist_ok=True)
    for filename, contents in samples.items():
        (upload_folder / filename).write_bytes(contents)

    assert client.get(
        "/api/uploads/samples/miranova_synthetic_survey_2027_formatted.pdf"
    ).status_code == 401
    assert _login(client, "analyst").status_code == 200

    for filename, contents in samples.items():
        response = client.get(f"/api/uploads/samples/{filename}")
        assert response.status_code == 200
        assert response.data == contents
        assert filename in response.headers["Content-Disposition"]

    assert client.get("/api/uploads/samples/not-a-sample.pdf").status_code == 404
