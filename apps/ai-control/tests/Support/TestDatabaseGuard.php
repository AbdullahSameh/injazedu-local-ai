<?php

namespace Tests\Support;

/**
 * PF-M1a (FR-625, D-PF-17): the panel's test-database guard, a pure predicate.
 *
 * `tests/bootstrap.php` calls it before PHPUnit runs any test. It is stricter than the Python guard
 * (`apps/ai-api/app/infrastructure/test_safety.py`, any name containing `_test`): the panel has one test database,
 * so only its exact name passes (operator decision, 2026-12-12). The host and runtime-database checks follow the
 * Python guard.
 */
final class TestDatabaseGuard
{
    public const REQUIRED_DATABASE = 'injaz_ai_test';

    /** An empty or absent host means the driver's default, a local socket or localhost. */
    private const LOCAL_HOSTS = ['localhost', '127.0.0.1', '::1', ''];

    /**
     * Return null when the panel's tests may run against this database, otherwise the reason they may not.
     *
     * @param  string  $database  the test connection's database name, as the tests would resolve it
     * @param  string|null  $host  the test connection's host
     * @param  string|null  $runtimeDatabase  `DB_DATABASE` from the runtime `.env`, or null when there is none
     */
    /**
     * Keys that make Laravel connect somewhere other than `database` on `host`: PostgresConnector::getDsn prefers
     * `connect_via_database`, and ConnectionFactory merges a `read` or `write` block over both. A `DB_URL` query
     * string can set any of them. The panel's test connection needs none, so each is refused (review fix,
     * 2026-12-13).
     */
    public const REFUSED_OVERRIDES = ['connect_via_database', 'read', 'write'];

    /**
     * Return null when the panel's tests may run on this resolved connection, otherwise the reason they may not:
     * a pgsql connection with no override, then the rules of `check()`.
     *
     * @param  array<string, mixed>  $connection  the default connection's configuration, `DB_URL` already merged
     * @param  string|null  $runtimeDatabase  `DB_DATABASE` from the runtime `.env`, or null when there is none
     */
    public static function checkConnection(array $connection, ?string $runtimeDatabase): ?string
    {
        $driver = $connection['driver'] ?? null;
        if ($driver !== 'pgsql') {
            return sprintf('driver "%s" is not "pgsql"', is_string($driver) ? $driver : json_encode($driver));
        }

        foreach (self::REFUSED_OVERRIDES as $key) {
            if (array_key_exists($key, $connection)) {
                return sprintf('the connection sets "%s", which would connect elsewhere', $key);
            }
        }

        $database = $connection['database'] ?? '';
        $host = $connection['host'] ?? null;

        return self::check(
            is_string($database) ? $database : '',
            is_string($host) || $host === null ? $host : json_encode($host),
            $runtimeDatabase,
        );
    }

    public static function check(string $database, ?string $host, ?string $runtimeDatabase): ?string
    {
        if ($database !== self::REQUIRED_DATABASE) {
            return sprintf('database name "%s" is not exactly "%s"', $database, self::REQUIRED_DATABASE);
        }

        if (! in_array($host ?? '', self::LOCAL_HOSTS, true)) {
            return sprintf('host "%s" is not local', $host);
        }

        if ($runtimeDatabase !== null && $runtimeDatabase !== '' && $database === $runtimeDatabase) {
            return sprintf('database "%s" is also the runtime database named in .env', $database);
        }

        return null;
    }
}
