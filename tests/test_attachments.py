from tests.test_api import register_and_login

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def test_attachments(client):
    _, owner = register_and_login(client, name="Filer")
    _, other = register_and_login(client, name="Snoop")
    t = client.post("/tickets", json={"title": "Screen is broken", "description": "See the attached screenshot."}, headers=owner).json()
    url = f"/tickets/{t['id']}/attachments"

    def send(name, data, headers=owner):
        return client.post(url, files={"file": (name, data)}, headers=headers)

    r = send("../../shot.png", PNG)
    assert r.status_code == 201 and r.json()["filename"] == "shot.png"
    got = client.get(f"{url}/{r.json()['id']}", headers=owner)
    assert got.content == PNG and got.headers["content-disposition"].startswith("attachment")
    assert client.get(f"{url}/{r.json()['id']}", headers=other).status_code == 404
    assert client.get(url, headers=other).status_code == 404
    assert send("x.png", PNG, other).status_code == 404
    assert send("page.html", b"<script></script>").status_code == 400
    assert send("fake.png", b"<script></script>").status_code == 400
    assert send("big.txt", b"a" * (5 * 1024 * 1024 + 1)).status_code == 413
    assert len(client.get(url, headers=owner).json()) == 1
