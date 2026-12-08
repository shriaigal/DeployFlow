"""Regression and multi-language detection tests for the universal AdapterRegistry."""
from __future__ import annotations

import json
from pathlib import Path

from app.services.analyzer import analyze


def test_python_flask_django_fastapi_streamlit(tmp_path: Path):
    flask_dir = tmp_path / "flask_app"
    flask_dir.mkdir()
    (flask_dir / "requirements.txt").write_text("Flask==3.0.3\nFlask-Limiter==3.7.0\n", encoding="utf-8")
    (flask_dir / "app.py").write_text("from flask import Flask\napp = Flask(__name__)\n", encoding="utf-8")
    res = analyze(flask_dir)
    assert res["language"] == "python"
    assert res["framework"] == "flask"

    dj_dir = tmp_path / "dj_app"
    dj_dir.mkdir()
    (dj_dir / "manage.py").write_text("os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')\n", encoding="utf-8")
    res = analyze(dj_dir)
    assert res["language"] == "python"
    assert res["framework"] == "django"

    fa_dir = tmp_path / "fa_app"
    fa_dir.mkdir()
    (fa_dir / "requirements.txt").write_text("fastapi\nuvicorn\n", encoding="utf-8")
    (fa_dir / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8")
    res = analyze(fa_dir)
    assert res["language"] == "python"
    assert res["framework"] == "fastapi"

    st_dir = tmp_path / "st_app"
    st_dir.mkdir()
    (st_dir / "requirements.txt").write_text("streamlit\n", encoding="utf-8")
    (st_dir / "app.py").write_text("import streamlit as st\nst.title('Hi')\n", encoding="utf-8")
    res = analyze(st_dir)
    assert res["language"] == "python"
    assert res["framework"] == "streamlit"


def test_javascript_and_typescript_frameworks(tmp_path: Path):
    # React + Vite
    rv = tmp_path / "react_vite"
    rv.mkdir()
    (rv / "package.json").write_text(json.dumps({"dependencies": {"react": "^18.0.0"}, "devDependencies": {"vite": "^5.0.0"}}))
    assert analyze(rv)["framework"] == "react-vite"

    # Next.js
    nx = tmp_path / "nextjs"
    nx.mkdir()
    (nx / "package.json").write_text(json.dumps({"dependencies": {"next": "14.0.0", "react": "18.0.0"}}))
    assert analyze(nx)["framework"] == "nextjs"

    # Angular
    ng = tmp_path / "angular"
    ng.mkdir()
    (ng / "package.json").write_text(json.dumps({"dependencies": {"@angular/core": "^22.0.1"}}))
    assert analyze(ng)["framework"] == "angular"

    # Vue
    vue = tmp_path / "vue"
    vue.mkdir()
    (vue / "package.json").write_text(json.dumps({"dependencies": {"vue": "^3.4.0"}}))
    assert analyze(vue)["framework"] == "vue"

    # NestJS
    nest = tmp_path / "nest"
    nest.mkdir()
    (nest / "package.json").write_text(json.dumps({"dependencies": {"@nestjs/core": "^10.0.0"}}))
    assert analyze(nest)["framework"] == "nestjs"

    # Express
    exp = tmp_path / "express"
    exp.mkdir()
    (exp / "package.json").write_text(json.dumps({"dependencies": {"express": "^4.19.0"}, "main": "server.js"}))
    (exp / "server.js").write_text("console.log('hi')", encoding="utf-8")
    assert analyze(exp)["framework"] == "express"

    # Deno
    dn = tmp_path / "deno"
    dn.mkdir()
    (dn / "deno.json").write_text("{}", encoding="utf-8")
    assert analyze(dn)["framework"] == "deno"


def test_juice_shop_style_fullstack_not_misdetected_as_python(tmp_path: Path):
    js_root = tmp_path / "juice-shop-master"
    (js_root / "frontend").mkdir(parents=True)
    (js_root / "ftp").mkdir(parents=True)
    (js_root / "ftp" / "helper.py").write_text("print('stray py')", encoding="utf-8")
    (js_root / "package.json").write_text(json.dumps({"name": "juice-shop", "dependencies": {"express": "4.19.0"}, "devDependencies": {"typescript": "5.0.0"}}))
    (js_root / "frontend" / "package.json").write_text(json.dumps({"dependencies": {"@angular/core": "^22.0.1"}}))
    res = analyze(tmp_path)
    assert res["language"] in ("typescript", "javascript", "multiple")
    assert res["framework"] != "flask"
    assert len(res["components"]) == 2


def test_java_php_dotnet_go_ruby_rust_static(tmp_path: Path):
    # Java Spring Boot (Maven)
    jv = tmp_path / "spring"
    jv.mkdir()
    (jv / "pom.xml").write_text("<project><dependencies><dependency><artifactId>spring-boot-starter-web</artifactId></dependency></dependencies></project>")
    assert analyze(jv)["framework"] == "spring-boot"

    # Java Gradle
    gr = tmp_path / "gradle"
    gr.mkdir()
    (gr / "build.gradle.kts").write_text("plugins { kotlin(\"jvm\") }")
    r_gr = analyze(gr)
    assert r_gr["language"] == "kotlin"
    assert r_gr["framework"] == "gradle"

    # PHP Laravel
    php = tmp_path / "laravel"
    php.mkdir()
    (php / "composer.json").write_text('{"require": {"laravel/framework": "^11.0"}}')
    assert analyze(php)["framework"] == "laravel"

    # .NET ASP.NET Core
    dn = tmp_path / "dotnet"
    dn.mkdir()
    (dn / "WebApi.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk.Web"></Project>')
    assert analyze(dn)["framework"] == "aspnet-core"

    # Go Gin
    go = tmp_path / "go_gin"
    go.mkdir()
    (go / "go.mod").write_text("module app\nrequire github.com/gin-gonic/gin v1.10.0\n")
    assert analyze(go)["framework"] == "gin"

    # Ruby Rails
    rb = tmp_path / "rails"
    rb.mkdir()
    (rb / "Gemfile").write_text("gem 'rails'\n")
    assert analyze(rb)["framework"] == "rails"

    # Rust Axum
    rs = tmp_path / "axum"
    rs.mkdir()
    (rs / "Cargo.toml").write_text('[dependencies]\naxum = "0.7"\n')
    assert analyze(rs)["framework"] == "axum"

    # Static HTML
    st = tmp_path / "static"
    st.mkdir()
    (st / "index.html").write_text("<h1>Hello</h1>")
    assert analyze(st)["framework"] == "static"


def test_monorepo_frontend_backend(tmp_path: Path):
    (tmp_path / "frontend").mkdir()
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend" / "package.json").write_text(json.dumps({"dependencies": {"react": "18.0.0"}, "devDependencies": {"vite": "5.0.0"}}))
    (tmp_path / "backend" / "requirements.txt").write_text("fastapi\n")
    (tmp_path / "backend" / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n")
    res = analyze(tmp_path)
    assert res["template"] == "monorepo"
    assert len(res["components"]) == 2
