<?php

/*
 * PHPUnit bootstrap (PF-M1a, FR-625, D-PF-17): refuse the whole run, before any test, unless the panel's tests would
 * use exactly `injaz_ai_test`, or its own copy in a parallel run, on a local host, and not the runtime database.
 *
 * The configuration is resolved the way a test resolves it: the same application, the `APP_ENV` phpunit.xml sets
 * (so `.env.testing` is read), any environment override, and a `DB_URL` merged as the database manager would merge
 * it. APP_ENV is not forced: a shell APP_ENV that would make the tests read `.env` instead is caught here too.
 */

use Dotenv\Dotenv;
use Illuminate\Container\Container;
use Illuminate\Foundation\Bootstrap\LoadConfiguration;
use Illuminate\Foundation\Bootstrap\LoadEnvironmentVariables;
use Illuminate\Support\ConfigurationUrlParser;
use Tests\Support\TestDatabaseGuard;

require __DIR__.'/../vendor/autoload.php';

// A parallel run (`vendor/bin/paratest`): in one shared database two tests lock each other (docs/plan/side/test-issue.md,
// D2). Set before the configuration is read, and checked below like any other name.
if (($process = getenv('TEST_TOKEN')) !== false) {
    $copy = TestDatabaseGuard::REQUIRED_DATABASE."_php{$process}";
    putenv("DB_DATABASE={$copy}");
    $_ENV['DB_DATABASE'] = $_SERVER['DB_DATABASE'] = $copy;
}

(static function (): void {
    $app = require __DIR__.'/../bootstrap/app.php';
    $app->bootstrapWith([LoadEnvironmentVariables::class, LoadConfiguration::class]);

    $config = $app->make('config');
    $default = (string) $config->get('database.default');
    $connection = (new ConfigurationUrlParser)->parseConfiguration(
        (array) $config->get("database.connections.{$default}", [])
    );

    $runtimeDatabase = null;
    $runtimeEnv = $app->basePath('.env');
    if (is_file($runtimeEnv)) {
        $runtimeDatabase = Dotenv::parse((string) file_get_contents($runtimeEnv))['DB_DATABASE'] ?? null;
    }

    // The whole resolved connection: a `connect_via_database`, `read` or `write` override is refused before the
    // name, host and runtime rules (review fix, 2026-12-13).
    $reason = TestDatabaseGuard::checkConnection($connection, $runtimeDatabase);

    // Leave no application behind: each test builds its own.
    $app->flush();
    Container::setInstance(null);

    if ($reason !== null) {
        fwrite(STDERR, "Refusing to run the panel tests (test-database guard, FR-625): {$reason}.\n"
            .'The panel tests run only against "'.TestDatabaseGuard::REQUIRED_DATABASE.'" on a local host, '
            ."configured in .env.testing. No test was run.\n");
        exit(1);
    }
})();
