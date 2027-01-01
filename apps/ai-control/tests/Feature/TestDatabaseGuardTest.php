<?php

namespace Tests\Feature;

use Illuminate\Support\ConfigurationUrlParser;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\TestCase;
use Tests\Support\TestDatabaseGuard;

/**
 * PF-M1a (FR-625, FR-626, D-PF-17): the panel's test-database guard, run at PHPUnit bootstrap.
 *
 * A plain PHPUnit test case: no application and no database connection, so every refusal is proved without a
 * misconfigured database existing. It lives under Feature because `scripts/check.sh` runs only that suite.
 */
class TestDatabaseGuardTest extends TestCase
{
    public function test_the_required_name_on_localhost_passes(): void
    {
        $this->assertNull(TestDatabaseGuard::check('injaz_ai_test', 'localhost', 'injaz_ai'));
    }

    public function test_the_required_name_is_exactly_injaz_ai_test(): void
    {
        $this->assertSame('injaz_ai_test', TestDatabaseGuard::REQUIRED_DATABASE);
    }

    /** @return array<string, array{string}> */
    public static function wrongNames(): array
    {
        return [
            'the runtime database' => ['injaz_ai'],
            'another _test database' => ['other_test'],
            'a longer name' => ['injaz_ai_test2'],
            'a fifth copy' => ['injaz_ai_test_php5'],
            'a copy with a longer number' => ['injaz_ai_test_php10'],
            'a copy without a number' => ['injaz_ai_test_php'],
            'a database of pytest' => ['injaz_ai_test_gw1'],
            'a different case' => ['INJAZ_AI_TEST'],
            'surrounding whitespace' => [' injaz_ai_test '],
            'an in-memory sqlite database' => [':memory:'],
            'an empty name' => [''],
        ];
    }

    /** Operator decision, 2027-01-01: one copy for each of the four processes of a parallel run. */
    public function test_its_four_copies_pass(): void
    {
        foreach ([1, 2, 3, 4] as $process) {
            $this->assertNull(TestDatabaseGuard::check("injaz_ai_test_php{$process}", 'localhost', 'injaz_ai'));
        }
    }

    #[DataProvider('wrongNames')]
    public function test_any_other_name_is_refused(string $database): void
    {
        $reason = TestDatabaseGuard::check($database, 'localhost', null);

        $this->assertNotNull($reason);
        $this->assertStringContainsString('injaz_ai_test', $reason);
    }

    public function test_a_remote_host_is_refused_and_named(): void
    {
        $reason = TestDatabaseGuard::check('injaz_ai_test', 'db.example.com', 'injaz_ai');

        $this->assertNotNull($reason);
        $this->assertStringContainsString('db.example.com', $reason);
    }

    /** @return array<string, array{?string}> */
    public static function localHosts(): array
    {
        return [
            'localhost' => ['localhost'],
            'IPv4 loopback' => ['127.0.0.1'],
            'IPv6 loopback' => ['::1'],
            'an empty host' => [''],
            'no host' => [null],
        ];
    }

    #[DataProvider('localHosts')]
    public function test_local_hosts_pass(?string $host): void
    {
        $this->assertNull(TestDatabaseGuard::check('injaz_ai_test', $host, 'injaz_ai'));
    }

    public function test_a_name_equal_to_the_runtime_database_is_refused(): void
    {
        $reason = TestDatabaseGuard::check('injaz_ai_test', 'localhost', 'injaz_ai_test');

        $this->assertNotNull($reason);
        $this->assertStringContainsString('runtime', $reason);
    }

    public function test_no_runtime_database_passes(): void
    {
        $this->assertNull(TestDatabaseGuard::check('injaz_ai_test', 'localhost', null));
        $this->assertNull(TestDatabaseGuard::check('injaz_ai_test', 'localhost', ''));
    }

    /*
     * Review fix (2026-12-13): the whole resolved connection, not only its `database` and `host`. Laravel connects
     * to `connect_via_database` in preference to `database` (PostgresConnector::getDsn), and a `read` or `write`
     * block overrides both (ConnectionFactory). Each can be set from a `DB_URL` query string, so a connection that
     * names `injaz_ai_test` could still reach another database.
     */

    public function test_a_plain_pgsql_connection_to_the_required_name_passes(): void
    {
        $this->assertNull(TestDatabaseGuard::checkConnection(
            ['driver' => 'pgsql', 'database' => 'injaz_ai_test', 'host' => 'localhost', 'port' => '5434'],
            'injaz_ai',
        ));
    }

    /** @return array<string, array{string, mixed}> */
    public static function connectionOverrides(): array
    {
        return [
            'connect_via_database' => ['connect_via_database', 'injaz_ai'],
            'a read block' => ['read', ['host' => 'db.example.com']],
            'a write block' => ['write', ['database' => 'injaz_ai']],
        ];
    }

    #[DataProvider('connectionOverrides')]
    public function test_a_connection_override_is_refused_and_named(string $key, mixed $value): void
    {
        $reason = TestDatabaseGuard::checkConnection(
            ['driver' => 'pgsql', 'database' => 'injaz_ai_test', 'host' => 'localhost', $key => $value],
            'injaz_ai',
        );

        $this->assertNotNull($reason);
        $this->assertStringContainsString($key, $reason);
    }

    public function test_connect_via_database_from_a_db_url_query_is_refused(): void
    {
        // The bootstrap's own parsing: the query string becomes connection options.
        $connection = (new ConfigurationUrlParser)->parseConfiguration([
            'driver' => 'pgsql',
            'url' => 'pgsql://ai_control@localhost:5434/injaz_ai_test?connect_via_database=injaz_ai',
        ]);

        $this->assertSame('injaz_ai_test', $connection['database']);
        $reason = TestDatabaseGuard::checkConnection($connection, 'injaz_ai');

        $this->assertNotNull($reason);
        $this->assertStringContainsString('connect_via_database', $reason);
    }

    public function test_a_driver_other_than_pgsql_is_refused(): void
    {
        $reason = TestDatabaseGuard::checkConnection(
            ['driver' => 'sqlite', 'database' => 'injaz_ai_test', 'host' => 'localhost'],
            'injaz_ai',
        );

        $this->assertNotNull($reason);
        $this->assertStringContainsString('pgsql', $reason);
    }

    public function test_the_connection_check_still_applies_the_name_host_and_runtime_rules(): void
    {
        $this->assertNotNull(TestDatabaseGuard::checkConnection(
            ['driver' => 'pgsql', 'database' => 'other_test', 'host' => 'localhost'], 'injaz_ai',
        ));
        $this->assertNotNull(TestDatabaseGuard::checkConnection(
            ['driver' => 'pgsql', 'database' => 'injaz_ai_test', 'host' => 'db.example.com'], 'injaz_ai',
        ));
        $this->assertNotNull(TestDatabaseGuard::checkConnection(
            ['driver' => 'pgsql', 'database' => 'injaz_ai_test', 'host' => ['localhost', 'db.example.com']], null,
        ));
        $this->assertNotNull(TestDatabaseGuard::checkConnection(
            ['driver' => 'pgsql', 'database' => 'injaz_ai_test', 'host' => 'localhost'], 'injaz_ai_test',
        ));
    }
}
