<?php

namespace Tests\Feature;

use App\Filament\Pages\AuditHistory;
use App\Filament\Pages\ChannelNumberDetails;
use App\Filament\Pages\Channels;
use App\Filament\Pages\MetaAppDetails;
use App\Filament\Pages\MetaApps;
use App\Filament\Pages\SystemAuditHistory;
use App\Models\ChannelNumber;
use App\Models\ChannelToken;
use App\Models\MetaApp;
use App\Models\MetaQuestion;
use App\Models\OutboundMessage;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Services\ChannelService;
use App\Services\FeatureService;
use Closure;
use Filament\Actions\Testing\TestAction;
use Illuminate\Database\QueryException;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use PDOException;
use ReflectionProperty;
use RuntimeException;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsChannelStatus;
use Tests\Feature\Concerns\SeedsMessages;
use Tests\Support\SignsIn;
use Tests\TestCase;
use Throwable;

/**
 * PF-M4b T1442 (FR-1414, FR-1415, FR-1420, SC-1404; specs/022 contracts/channels-panel.md S1–S6): a typed secret goes in and
 * never comes out. Every form is filled with a planted value, on the good path and on each error we can cause. Then the value,
 * and its first characters as a stack trace would cut it, are searched in every answer, both histories, the session, the cache,
 * the log and every table that the panel may read.
 *
 * Amended by CM-M2 (2026-12-30), T1522 (FR-1510; specs/023 contracts/channels-panel.md N1): the PIN of a number goes the same way.
 * It is too short to be searched by its first characters, so it is searched whole. And no form asks for an end date any more.
 */
class SecretsNeverLeaveTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsChannelStatus;
    use SeedsMessages;
    use SignsIn;

    /** A stack trace shows the first 15 characters of a text. */
    private const SHOWN_IN_A_TRACE = 12;

    private Tenant $tenant;

    private User $manager;

    private User $platform;

    private MetaApp $own;

    private MetaApp $shared;

    private ChannelToken $token;

    private string $log;

    /** @var list<string> */
    private array $typed = [];

    /** @var list<string> everything the server has answered */
    private array $answers = [];

    /** Asked before each statement of the database; it may throw. */
    private ?Closure $refuse = null;

    protected function setUp(): void
    {
        parent::setUp();
        $this->tenant = $this->tenant('leakage-two');
        $this->manager = $this->managerOf($this->tenant);
        $this->platform = $this->superAdmin();
        app(FeatureService::class)->switchOrganisation($this->platform, $this->tenant, 'channels', true);
        $this->own = $this->app_($this->tenant, $this->manager);
        $this->shared = $this->app_(null, $this->platform, 'Shared app');
        $this->token = app(ChannelService::class)->addToken($this->manager, $this->tenant, $this->own->id, self::ACCESS_TOKEN);
        DB::connection()->beforeExecuting(function (string $sql, array $bindings): void {
            $this->refuse && ($this->refuse)($sql, $bindings);
        });
        $this->log = tempnam(sys_get_temp_dir(), 'secrets-never-leave');
        config(['logging.default' => 'planted', 'logging.channels.planted' => ['driver' => 'single', 'path' => $this->log, 'level' => 'debug']]);
    }

    protected function tearDown(): void
    {
        @unlink($this->log);
        parent::tearDown();
    }

    /** A value that nothing else contains, from its first character on. */
    private function plant(): string
    {
        return $this->typed[] = 'pl'.bin2hex(random_bytes(20));
    }

    private function as(User $user): void
    {
        $this->openPanel($user, $this->tenant);
        $this->nextRequest();
    }

    /** What travels to the browser, headers and page state included. */
    private function note(Testable $page): Testable
    {
        $state = (new ReflectionProperty($page, 'lastState'))->getValue($page);
        $this->answers[] = $state->getResponse()->getContent().json_encode([$state->getHtml(), $state->getSnapshot(), $state->getEffects()], JSON_UNESCAPED_SLASHES);

        return $page;
    }

    /**
     * Every form that takes a secret.
     *
     * @return array<string, array{0: User, 1: Closure(): Testable, 2: string, 3: array<string, mixed>, 4: array<string, mixed>}>
     */
    private function forms(): array
    {
        $channels = fn (): Testable => Livewire::test(Channels::class);
        $list = fn (): Testable => Livewire::test(MetaApps::class);
        $details = fn (): Testable => Livewire::test(MetaAppDetails::class, ['app' => (string) $this->shared->id]);

        return [
            'an own app' => [$this->manager, $channels, 'add_own_app', ['name' => 'One more', 'meta_app_id' => $this->metaId()], []],
            'an app secret' => [$this->manager, $channels, 'set_app_secret', ['leaked' => 'no'], ['app' => $this->own->id, 'replace' => true]],
            'an access token' => [$this->manager, $channels, 'add_access_token', ['app_id' => $this->own->id], []],
            'another access token' => [$this->manager, $channels, 'set_access_token', [], ['token' => $this->token->id, 'replace' => true]],
            'a platform app' => [$this->platform, $list, 'add_platform_app', ['name' => 'One more', 'meta_app_id' => $this->metaId()], []],
            'its app secret' => [$this->platform, $details, 'set_app_secret', ['leaked' => 'yes'], ['app' => $this->shared->id, 'replace' => true]],
        ];
    }

    /** Fill a form and press its button, as a browser does. An error that nobody expected is written to the log, as in production. */
    private function fill(string $form, array $changed = []): ?Testable
    {
        [$user, $open, $action, $data, $arguments] = $this->forms()[$form];
        $this->as($user);
        $page = $this->note($open());
        try {
            $this->submit($page, $action, [...$data, 'value' => $this->plant(), ...$changed], $arguments);
        } catch (Throwable $e) {
            report($e);

            return null;
        }
        $this->note($page);
        // What the page says next, too.
        return $this->note($page->call('$refresh'));
    }

    /** S6: the search. */
    private function assertNothingFound(): void
    {
        foreach ([[$this->manager, AuditHistory::class], [$this->platform, SystemAuditHistory::class], [$this->manager, Channels::class], [$this->platform, MetaApps::class]] as [$user, $page]) {
            $this->as($user);
            $this->note(Livewire::test($page));
        }
        $places = [
            'an answer' => implode("\n", $this->answers),
            'the session' => serialize(session()->all()),
            'the cache' => serialize((new ReflectionProperty($store = Cache::store()->getStore(), 'storage'))->getValue($store)),
            'the log' => (string) file_get_contents($this->log),
            ...$this->tables(),
        ];
        $this->assertGreaterThan(60, count($places), 'the tables that the panel may read');
        $this->assertNotEmpty($this->typed);
        foreach ($this->typed as $value) {
            foreach ($places as $place => $text) {
                foreach ([substr($value, 0, self::SHOWN_IN_A_TRACE), substr(bin2hex($value), 0, 30), substr(base64_encode($value), 0, 15)] as $needle) {
                    $this->assertFalse(str_contains($text, $needle), "A typed value is in {$place}.");
                }
            }
        }
    }

    /** @return array<string, string> every column of every table and view that the panel's login may read */
    private function tables(): array
    {
        $columns = DB::select("SELECT c.oid::regclass::text AS name, string_agg(quote_ident(a.attname), ', ') AS columns
            FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
            WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'v', 'm', 'p')
              AND has_column_privilege(c.oid, a.attnum, 'SELECT') GROUP BY c.oid");
        $tables = [];
        foreach ($columns as $table) {
            $rows = DB::select("SELECT ROW({$table->columns})::text AS shown FROM {$table->name}");
            $tables[$table->name] = implode("\n", array_column($rows, 'shown'));
        }

        return $tables;
    }

    /** The values did arrive where they should: sealed, and each reader can open its own. */
    public function test_on_the_good_path(): void
    {
        $this->watchTheVault();
        foreach (array_keys($this->forms()) as $form) {
            $before = (int) VaultSecret::max('id');
            $page = $this->fill($form);
            $this->assertNotNull($page, $form);
            $page->assertHasNoErrors();
            $value = end($this->typed);
            $secret = VaultSecret::where('id', '>', $before)->where('kind', '<>', 'verify_token')->sole();
            $this->assertSame([$value], array_values(array_unique($this->openedOf($secret->id))), $form);
        }
        $this->assertCount(6, $this->typed);
        $this->assertNothingFound();
    }

    /** S2: another field is wrong, so the form stays open, and the secret is typed again. */
    public function test_when_another_field_is_wrong(): void
    {
        foreach (['an own app' => 'meta_app_id', 'an app secret' => 'leaked', 'an access token' => 'app_id', 'a platform app' => 'name', 'its app secret' => 'leaked'] as $form => $field) {
            $page = $this->fill($form, [$field => null]);
            $page->assertHasErrors("mountedActions.0.data.{$field}")->assertSet('mountedActions.0.data.value', null);
        }
        // Refused by the service, beside its field.
        $page = $this->fill('an own app', ['meta_app_id' => $this->own->meta_app_id]);
        $this->assertRefusedAt($page, 'meta_app_id', 'This App ID is already registered.');
        $this->assertNothingFound();
    }

    /** The value itself is wrong: too long, a space inside, a list instead of a text. */
    public function test_when_the_value_is_wrong(): void
    {
        foreach (array_keys($this->forms()) as $form) {
            $this->fill($form, ['value' => $this->plant().' '.$this->plant()])->assertHasErrors('mountedActions.0.data.value');
            $this->fill($form, ['value' => $this->plant().str_repeat('x', 6000)])->assertHasErrors('mountedActions.0.data.value');
            $this->fill($form, ['value' => ['one' => $this->plant()]]);
        }
        $this->assertNothingFound();
    }

    /** S2 of the vault contract: the server has no key yet. */
    public function test_when_there_is_no_key(): void
    {
        DB::statement('CREATE TEMP TABLE vault_keys (LIKE public.vault_keys INCLUDING ALL)');
        foreach (array_keys($this->forms()) as $form) {
            $this->fill($form)->assertNotified('The server has no key for this secret yet, so it cannot be saved. The operator creates it with the key script.');
        }
        $this->assertNothingFound();
    }

    /** The key was replaced a moment ago: once, and then again and again. */
    public function test_when_the_key_is_retired(): void
    {
        foreach ([1, 99] as $times) {
            foreach (array_keys($this->forms()) as $form) {
                $left = $times;
                $this->refuse = function (string $sql, array $bindings) use (&$left): void {
                    if (str_starts_with($sql, 'INSERT INTO vault_sealed') && $left-- > 0) {
                        throw new QueryException('pgsql', $sql, $bindings, new PDOException('ERROR: vault_key_retired'));
                    }
                };
                $page = $this->fill($form);
                $times === 1 ? $page->assertHasNoErrors()->assertNotified('Saved') : $page->assertNotified('It could not be saved. Nothing was changed.');
            }
        }
        $this->assertNothingFound();
    }

    /** S4: the database refuses at each step of the saving, one after the other. */
    public function test_when_the_database_refuses(): void
    {
        foreach (['"vault_secrets"', 'INSERT INTO vault_sealed', '"audit_events"'] as $step) {
            foreach (array_keys($this->forms()) as $form) {
                $this->refuse = function (string $sql, array $bindings) use ($step): void {
                    if (stripos($sql, 'insert') === 0 && str_contains($sql, $step)) {
                        throw new QueryException('pgsql', $sql, $bindings, new PDOException('ERROR: planted refusal'));
                    }
                };
                $this->fill($form)->assertNotified('It could not be saved. Nothing was changed.');
            }
        }
        $this->refuse = null;
        $this->assertStringContainsString('An act on a channel was not saved.', file_get_contents($this->log));
        $this->assertStringNotContainsString('planted refusal', file_get_contents($this->log));
        $this->assertNothingFound();
    }

    /** An error of our own code, with its whole stack in the log. */
    public function test_when_something_breaks(): void
    {
        $this->assertSame('0', (string) (int) ini_get('zend.exception_ignore_args'), 'a trace with arguments, or this proves nothing');
        foreach (['"vault_secrets"', 'INSERT INTO vault_sealed', '"audit_events"'] as $step) {
            foreach (array_keys($this->forms()) as $form) {
                $this->refuse = function (string $sql) use ($step): void {
                    if (stripos($sql, 'insert') === 0 && str_contains($sql, $step)) {
                        throw new RuntimeException('planted break');
                    }
                };
                $this->assertNull($this->fill($form), "{$form}, {$step}");
            }
        }
        $this->refuse = null;
        $log = file_get_contents($this->log);
        $this->assertSame(18, substr_count($log, 'planted break {'));
        $this->assertStringContainsString('SensitiveParameterValue', $log);
        $this->assertNothingFound();
    }

    // --- The PIN of a number (023 N1) ---

    /** Six digits that nothing else on the way contains: neither an id, nor a time, nor a fingerprint. */
    private function plantPin(): string
    {
        return $this->typed[] = '7'.random_int(10_000, 99_999);
    }

    private function register(ChannelNumber $number, #[\SensitiveParameter] mixed $typed): ?Testable
    {
        $this->as($this->manager);
        $page = $this->note(Livewire::test(ChannelNumberDetails::class, ['number' => (string) $number->id]));
        try {
            $this->submit($page, 'register_number', ['value' => $typed], ['number' => $number->id]);
        } catch (Throwable $e) {
            report($e);

            return null;
        }
        $this->note($page);

        return $this->note($page->call('$refresh'));
    }

    private function newNumber(): ChannelNumber
    {
        $account = $this->connectedAccount($this->manager, $this->tenant, $this->own);
        $number = $this->number($this->manager, $this->tenant, $account);
        $this->metaLists($account, $number->external_id, ['registered' => false]);

        return $number;
    }

    /** An ID, a time or a cipher text may hold six digits by chance, so only the digits that stand alone count. */
    private function assertNoPinFound(ChannelNumber $number): void
    {
        foreach ([[$this->manager, AuditHistory::class, []], [$this->platform, SystemAuditHistory::class, []], [$this->manager, ChannelNumberDetails::class, ['number' => (string) $number->id]]] as [$user, $page, $with]) {
            $this->as($user);
            $this->note(Livewire::test($page, $with));
        }
        $places = [
            'an answer' => implode("\n", $this->answers),
            'the session' => serialize(session()->all()),
            'the cache' => serialize((new ReflectionProperty($store = Cache::store()->getStore(), 'storage'))->getValue($store)),
            'the log' => (string) file_get_contents($this->log),
            ...$this->tables(),
        ];
        $this->assertNotEmpty($this->typed);
        foreach ($this->typed as $pin) {
            foreach ($places as $place => $text) {
                $this->assertSame(0, preg_match("/(?<![0-9a-zA-Z.])(?:{$pin}|".bin2hex($pin).'|'.preg_quote(base64_encode($pin)).')(?![0-9a-zA-Z])/', $text), "A PIN is in {$place}.");
            }
        }
    }

    public function test_a_pin_never_comes_out(): void
    {
        $number = $this->newNumber();
        $this->register($number, '12'.$this->plantPin())->assertHasErrors('mountedActions.0.data.value');
        $this->register($number, $this->plantPin().' x')->assertHasErrors('mountedActions.0.data.value');
        $this->register($number, ['one' => $this->plantPin()]);
        // The database refuses, and our own code breaks, at each step.
        foreach (['meta_questions', '"audit_events"'] as $step) {
            foreach ([true, false] as $byTheDatabase) {
                $this->refuse = function (string $sql, array $bindings) use ($step, $byTheDatabase): void {
                    if (stripos($sql, 'insert') === 0 && str_contains($sql, $step)) {
                        throw $byTheDatabase ? new QueryException('pgsql', $sql, $bindings, new PDOException('ERROR: planted refusal')) : new RuntimeException('planted break');
                    }
                };
                $page = $this->register($number, $this->plantPin());
                $byTheDatabase ? $page->assertNotified('It could not be saved. Nothing was changed.') : $this->assertNull($page);
            }
        }
        $this->refuse = null;
        $this->assertSame(2, substr_count(file_get_contents($this->log), 'planted break {'));
        $this->assertSame(0, MetaQuestion::where('kind', 'register')->count());

        $this->register($number, $this->plantPin())->assertHasNoErrors();
        $this->assertSame(1, MetaQuestion::where('kind', 'register')->count());
        $this->register($number, $this->plantPin())->assertNotified('Wait 10 seconds before the next question.')->assertSet('mountedActions.0.data.value', null);
        $this->assertNoPinFound($number);
    }

    // --- The words of a test message (CM-M2 T1576, FR-1552) ---

    /** They are in the conversation, where they belong. The log never has them, nor the name of a file or of a person. */
    public function test_the_words_of_a_test_message_reach_no_log(): void
    {
        Storage::fake('uploads');
        $number = $this->number($this->manager, $this->tenant, $this->connectedAccount($this->manager, $this->tenant, $this->own));
        app(ChannelService::class)->switchSending($this->manager, $this->tenant, $number->id, true);
        $person = $this->came($number, name: $this->plant())['contact'];
        $send = function (array $data) use ($number, $person): ?Testable {
            $this->as($this->manager);
            $this->inOrganisation($this->tenant); // An act that was undone has undone this too, inside a test's own transaction.
            $page = Livewire::test(ChannelNumberDetails::class, ['number' => (string) $number->id])
                ->mountAction(TestAction::make('send_test_message')->arguments(['number' => $number->id]));
            try {
                foreach (['kind' => 'text', ...$data, 'to' => $person] as $field => $value) {
                    $page->set("mountedActions.0.data.{$field}", $value);
                }

                return $page->call('callMountedAction');
            } catch (Throwable $e) {
                report($e);

                return null;
            }
        };
        $messages = [
            fn (): array => ['text' => $this->plant()],
            fn (): array => ['kind' => 'file', 'caption' => $this->plant(), 'file' => [UploadedFile::fake()->createWithContent($this->plant().'.png', "\x89PNG\r\n\x1a\n".$this->plant())]],
        ];
        foreach ($messages as $message) {
            foreach (['enqueue_outbound', '"audit_events"'] as $step) {
                foreach ([true, false] as $byTheDatabase) {
                    $this->refuse = function (string $sql, array $bindings) use ($step, $byTheDatabase): void {
                        if (str_contains($sql, $step)) {
                            throw $byTheDatabase ? new QueryException('pgsql', $sql, $bindings, new PDOException('ERROR: '.implode(' ', $this->typed))) : new RuntimeException('planted break');
                        }
                    };
                    $page = $send($message());
                    $byTheDatabase ? $page->assertNotified('It could not be saved. Nothing was changed.') : $this->assertNull($page);
                }
            }
            $this->refuse = null;
            $send($message())->assertHasNoErrors();
        }
        $this->assertSame(2, OutboundMessage::query()->where('channel_account_id', $number->id)->count());
        $log = file_get_contents($this->log);
        $this->assertSame([4, 4], [substr_count($log, 'planted break {'), substr_count($log, 'An act on a channel was not saved.')]);
        foreach ($this->typed as $value) {
            $this->assertStringNotContainsString(substr($value, 0, self::SHOWN_IN_A_TRACE), $log);
        }
    }

    /** S5: the verify token is in the one answer that made it, as an event, and nowhere else. */
    public function test_the_verify_token_is_shown_once(): void
    {
        $address = $this->own->mainAddress;
        $this->as($this->manager);
        $page = $this->submit(Livewire::test(Channels::class), 'make_verify_token', [], ['address' => $address->id]);
        $token = null;
        $page->assertDispatched('verify-token-made', function (string $name, array $sent) use (&$token, $address): bool {
            $token = $sent['token'];

            return $sent['address'] === $address->url();
        });
        $this->assertMatchesRegularExpression('/\A[0-9a-f]{48}\z/', $token);
        $this->typed[] = $token;
        $state = (new ReflectionProperty($page, 'lastState'))->getValue($page);
        $this->assertStringNotContainsString($token, $state->getHtml().json_encode($state->getSnapshot()));
        // The next answers of the same page, and a new page.
        $this->note($page->call('$refresh'));
        $this->note($page->mountAction('add_number'));
        $this->assertNothingFound();
    }

    /** S1. */
    public function test_the_fields_have_no_eye_and_are_empty(): void
    {
        foreach ($this->forms() as $form => [$user, $open, $action, , $arguments]) {
            $this->as($user);
            $page = $open()->mountAction(\Filament\Actions\Testing\TestAction::make($action)->arguments($arguments));
            $page->assertSet('mountedActions.0.data.value', null);
            $html = $page->getMountedActionModalHtml();
            preg_match('/<input[^>]*mountedActions\.0\.data\.value[^>]*>/s', $html, $input);
            $this->assertNotEmpty($input, $form);
            $this->assertStringContainsString('type="password"', $input[0]);
            $this->assertStringContainsString('autocomplete="new-password"', $input[0]);
            $this->assertStringNotContainsString('isPasswordRevealed', $html);
            // It asks the server only when the button is pressed.
            $this->assertStringNotContainsString('.live', $input[0]);
        }
    }
}
