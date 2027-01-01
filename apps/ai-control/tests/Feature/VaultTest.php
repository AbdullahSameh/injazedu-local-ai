<?php

namespace Tests\Feature;

use App\Models\MetaApp;
use App\Models\VaultSecret;
use App\Services\SecretService;
use App\Support\Vault;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use PHPUnit\Framework\Attributes\DataProvider;
use ReflectionClass;
use ReflectionMethod;
use SensitiveParameter;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/** PF-M4b T1414 (FR-1413…FR-1416, SC-1404; specs/022 contracts/vault.md S): a value goes in sealed, for its readers alone. */
class VaultTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use UsesTenancyFixtures;

    private SecretService $secrets;

    protected function setUp(): void
    {
        parent::setUp();
        $this->watchTheVault();
        $this->secrets = app(SecretService::class);
    }

    public function test_each_kind_is_sealed_for_exactly_its_readers(): void
    {
        $tenant = $this->tenant();
        $actor = $this->managerOf($tenant);
        $app = $this->app_($tenant, $actor);
        $token = app(\App\Services\ChannelService::class)->addToken($actor, $tenant, $app->id, self::ACCESS_TOKEN);
        $verify = $this->secrets->makeVerifyToken($actor, $tenant, $app->mainAddress);
        $secret = $this->secrets->set($actor, $tenant, $app, 'another-app-secret', leaked: false);

        $this->assertSame(['ingress' => 'another-app-secret', 'worker' => 'another-app-secret'], $this->openedOf($secret->id));
        $this->assertSame(['worker' => self::ACCESS_TOKEN], $this->openedOf(VaultSecret::where('token_id', $token->id)->value('id')));
        $current = VaultSecret::where('address_id', $app->mainAddress->id)->current()->value('id');
        $this->assertSame(['ingress' => $verify], $this->openedOf($current));
        $this->assertSame(48, strlen($verify));
    }

    public function test_the_panels_login_cannot_read_what_it_stored(): void
    {
        $this->app_($this->tenant());
        foreach (['SELECT sealed FROM vault_sealed', 'UPDATE vault_sealed SET sealed = sealed', 'DELETE FROM vault_sealed'] as $sql) {
            try {
                DB::transaction(fn () => DB::statement($sql));
                $this->fail("Allowed: {$sql}");
            } catch (\Illuminate\Database\QueryException $e) {
                $this->assertSame('42501', (string) $e->getCode());
            }
        }
    }

    /** @return array<string, array{0: string, 1: string}> */
    public static function copied(): array
    {
        return [
            'spaces and a line break' => ["  value-1\r\n", 'value-1'],
            'a no-break space' => ["\u{00A0}value-1\u{00A0}", 'value-1'],
            'marks of the text direction' => ["\u{200F}value-1\u{200E}\u{FEFF}", 'value-1'],
        ];
    }

    #[DataProvider('copied')]
    public function test_what_copying_put_around_it_is_removed(string $typed, string $value): void
    {
        $this->assertSame($value, Vault::clean($typed));
    }

    public function test_what_cannot_be_a_value_is_refused(): void
    {
        $tenant = $this->tenant();
        $actor = $this->managerOf($tenant);
        $app = $this->app_($tenant, $actor);
        $before = VaultSecret::count();
        foreach (['', "  \n", 'two words', "a\nb", "a\u{200F}b", 'قيمة', "\xff\xfe", str_repeat('a', 4097)] as $typed) {
            $this->assertChannelRefused(
                fn () => $this->secrets->set($actor, $tenant, $app, $typed, leaked: false),
                'The value is empty, too long, or has a space inside.', 'value',
            );
        }
        $this->assertSame($before, VaultSecret::count());
        $this->assertSame(str_repeat('a', 4096), Vault::clean(str_repeat('a', 4096)));
    }

    public function test_without_a_key_nothing_is_stored_anywhere(): void
    {
        $tenant = $this->tenant();
        $actor = $this->managerOf($tenant);
        $app = $this->app_($tenant, $actor);
        // The panel may not touch the keys, so a temporary copy without the worker's key stands in front of them.
        DB::statement("CREATE TEMP TABLE vault_keys AS SELECT * FROM public.vault_keys WHERE reader = 'ingress'");
        $sentence = 'The server has no key for this secret yet, so it cannot be saved. The operator creates it with the key script.';
        $apps = MetaApp::count();
        $rows = VaultSecret::query()->orderBy('id')->get()->toArray();

        $this->assertChannelRefused(fn () => $this->secrets->set($actor, $tenant, $app, 'new-value', leaked: false), $sentence);
        $this->assertChannelRefused(fn () => $this->app_($tenant, $actor), $sentence);
        $this->assertSame($apps, MetaApp::count());
        $this->assertSame($rows, VaultSecret::query()->orderBy('id')->get()->toArray());
        // The verify token needs the public service's key alone.
        $this->assertSame(48, strlen($this->secrets->makeVerifyToken($actor, $tenant, $app->mainAddress)));
    }

    /** S3. The database's refusal is played once by a temporary table with the same rule. */
    public function test_a_key_that_was_rotated_in_between_is_read_again(): void
    {
        $tenant = $this->tenant();
        $actor = $this->managerOf($tenant);
        $app = $this->app_($tenant, $actor);
        $this->refusingVault(times: 1);
        $secret = $this->secrets->set($actor, $tenant, $app, 'new-value', leaked: false);
        $this->assertSame(['ingress' => 'new-value', 'worker' => 'new-value'], $this->openedOf($secret->id));
        $this->assertSame(2, DB::table('vault_sealed')->where('secret_id', $secret->id)->count());

        $this->refusingVault(times: 2);
        $rows = VaultSecret::query()->orderBy('id')->get()->toArray();
        $this->assertChannelRefused(
            fn () => $this->secrets->set($actor, $tenant, $app, 'newer-value', leaked: false), 'It could not be saved. Nothing was changed.',
        );
        $this->assertSame($rows, VaultSecret::query()->orderBy('id')->get()->toArray());
    }

    private function refusingVault(int $times): void
    {
        DB::unprepared(<<<SQL
            DROP TABLE IF EXISTS pg_temp.vault_sealed;
            DROP SEQUENCE IF EXISTS pg_temp.refusals;
            CREATE TEMP SEQUENCE refusals;
            CREATE TEMP TABLE vault_sealed (secret_id bigint, key_id bigint, sealed bytea);
            CREATE OR REPLACE FUNCTION pg_temp.refuse() RETURNS trigger LANGUAGE plpgsql AS \$\$
            BEGIN
                IF nextval('pg_temp.refusals') <= {$times} THEN
                    RAISE EXCEPTION 'vault_key_retired' USING ERRCODE = 'check_violation';
                END IF;
                RETURN NEW;
            END \$\$;
            CREATE TRIGGER refuse BEFORE INSERT ON pg_temp.vault_sealed FOR EACH ROW EXECUTE FUNCTION pg_temp.refuse();
            SQL);
    }

    /** CM-M2 T1514, D-CM-40: `app/infrastructure/vault.py` sealed this for the public half of the worker's test key. */
    public function test_what_python_sealed_is_the_same_kind_of_box(): void
    {
        $sealed = 'c467ed6b5ca2c748f1c52e9a09861656bfa48532bfb8075513b495b562db88776bb39232'
            .'63a741b3d72973119ebca37245c8d6dc4dca5acb1bd48a2afd343bda5f1464c7032f8781';
        $this->assertSame('sealed by Python: worker', sodium_crypto_box_seal_open(sodium_hex2bin($sealed), $this->testKeyPair('worker')));
    }

    public function test_the_fingerprint(): void
    {
        $this->assertSame(substr(hash('sha256', 'value-1'), 0, 8), Vault::fingerprint('value-1'));
        // CM-M2 T1514: Python's `test_the_fingerprint_is_the_panels` has the same value.
        $this->assertSame('50d6517a', Vault::fingerprint('planted-value-4711'));
        $app = $this->app_($this->tenant());
        $secret = VaultSecret::where('app_id', $app->id)->firstOrFail();
        $this->assertMatchesRegularExpression('/\A[0-9a-f]{8}\z/', $secret->fingerprint);
    }

    /** S6: no stack trace may show a value. */
    public function test_every_parameter_that_holds_a_value_is_marked(): void
    {
        $holding = 0;
        foreach ([Vault::class, SecretService::class, \App\Services\MetaAppService::class, \App\Services\ChannelService::class] as $class) {
            foreach ((new ReflectionClass($class))->getMethods(ReflectionMethod::IS_PUBLIC | ReflectionMethod::IS_PRIVATE) as $method) {
                foreach ($method->getParameters() as $parameter) {
                    if (in_array($parameter->getName(), ['value', 'typed', 'typedSecret', 'token', 'secretValue'], true)
                        && (string) $parameter->getType() === 'string') {
                        $holding++;
                        $this->assertNotEmpty($parameter->getAttributes(SensitiveParameter::class), "{$class}::{$method->getName()}");
                    }
                }
            }
        }
        $this->assertGreaterThanOrEqual(8, $holding);
    }
}
