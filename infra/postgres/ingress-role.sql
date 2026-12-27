-- PF-M4a (E3; specs/021-pf-m4a-public-ingress/data-model.md §1). Run by scripts/ingress_role.sh as the
-- cluster superuser, once in each database, while Postgres runs. The script sets `ingress_password`.
--
-- The login of the public webhook service. Its only right on a table comes with revision 0020.

-- Should a statement below fail, Postgres must not repeat the password in its log.
SET log_min_error_statement = panic;
SET log_statement = 'none';
SET log_min_duration_statement = -1;

SELECT NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ai_ingress') AS missing \gset
\if :missing
CREATE ROLE ai_ingress;
\endif
ALTER ROLE ai_ingress LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  PASSWORD :'ingress_password';

-- Contract D5: the DETAIL of a refused row repeats a customer's words, and the CONTEXT of unreadable
-- JSON too. `terse` leaves out both, and the login cannot change it.
ALTER ROLE ai_ingress SET log_error_verbosity = 'terse';
ALTER ROLE ai_ingress SET log_parameter_max_length = 0;
ALTER ROLE ai_ingress SET log_parameter_max_length_on_error = 0;

GRANT USAGE ON SCHEMA public TO ai_ingress;

SELECT 'ai_ingress ready in ' || current_database();
