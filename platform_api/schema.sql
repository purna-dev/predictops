CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS ops;
CREATE TABLE IF NOT EXISTS ops.models (
  version integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  fingerprint text NOT NULL UNIQUE, pipeline text NOT NULL, source text NOT NULL,
  metrics jsonb NOT NULL, params jsonb NOT NULL, dataset jsonb NOT NULL,
  created timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS ops.active (
  singleton boolean PRIMARY KEY CHECK(singleton), version integer NOT NULL REFERENCES ops.models
);
CREATE TABLE IF NOT EXISTS ops.runbooks (
  title text PRIMARY KEY, advice text NOT NULL, embedding vector(256) NOT NULL
);
CREATE TABLE IF NOT EXISTS ops.predictions (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  version integer NOT NULL REFERENCES ops.models, risk double precision NOT NULL,
  created timestamptz NOT NULL DEFAULT now()
);
