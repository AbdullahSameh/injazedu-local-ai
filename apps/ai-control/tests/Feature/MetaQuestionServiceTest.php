<?php

namespace Tests\Feature;

use App\Models\ChannelNumber;
use App\Models\MetaApp;
use App\Models\MetaQuestion;
use App\Models\Tenant;
use App\Models\User;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use App\Services\ChannelService;
use App\Services\MetaQuestionService;
use App\Support\ChannelStatus;
use Illuminate\Database\QueryException;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * CM-M2 T1520 (FR-1501, FR-1502, FR-1507, FR-1509…FR-1511, FR-1558; specs/023 contracts/asking-meta.md Q6, C5, R): what a person
 * asks of Meta is a row, and a PIN goes in sealed.
 */
class MetaQuestionServiceTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use UsesTenancyFixtures;

    private const WAIT = 'Wait 10 seconds before the next question.';

    private MetaQuestionService $questions;

    private Tenant $tenant;

    private User $actor;

    private MetaApp $app_;

    private WhatsappAccount $account;

    private WhatsappConnection $connection;

    protected function setUp(): void
    {
        parent::setUp();
        $this->questions = app(MetaQuestionService::class);
        $this->tenant = $this->tenant();
        $this->actor = $this->managerOf($this->tenant);
        $this->app_ = $this->app_($this->tenant, $this->actor);
        $token = app(ChannelService::class)->addToken($this->actor, $this->tenant, $this->app_->id, self::ACCESS_TOKEN);
        $this->account = $this->account($this->actor, $this->tenant, $this->app_, token: $token->id);
        $this->connection = $this->account->connections()->sole();
        $this->answerAll(ago: 60);
    }

    private function answerAll(int $ago = 0, string $code = 'ok'): void
    {
        MetaQuestion::whereNull('answered_at')->get()->each(fn (MetaQuestion $q) => $this->metaAnswered($q->id, $code, $ago));
    }

    private function newest(): MetaQuestion
    {
        return MetaQuestion::orderByDesc('id')->firstOrFail();
    }

    public function test_a_test_of_the_connection_is_a_question_and_an_entry(): void
    {
        $before = $this->lastEvent();
        $this->questions->test($this->actor, $this->tenant, $this->connection->id);
        $question = $this->newest();
        $this->assertSame(
            [$this->tenant->id, $this->connection->id, null, 'connection', $this->actor->id, null, null],
            [$question->tenant_id, $question->connection_id, $question->channel_account_id, $question->kind, $question->asked_by_user_id, $question->taken_at, $question->code],
        );
        $this->assertOneEvent($before, 'whatsapp_account.tested', $this->tenant->id, ['app_id' => $this->app_->id]);
    }

    /** Q6, and two people at once: the account is locked, so the second one reads the first one's question. */
    public function test_a_moment_between_two_questions(): void
    {
        $ask = fn (?User $who = null) => $this->questions->test($who ?? $this->actor, $this->tenant, $this->connection->id);
        $ask();
        $this->assertChannelRefused($ask, self::WAIT);
        $this->assertChannelRefused(fn () => $ask($this->superAdmin()), self::WAIT);
        $this->answerAll(ago: 5);
        $this->assertChannelRefused($ask, self::WAIT);
        $this->changeRow('meta_questions', $this->newest()->id, ['answered_at' => $this->ago(11)]);
        $ask();
        // One of a job counts once it is answered, and does not stop a person while it waits: it may wait for an hour.
        $this->answerAll(ago: 60);
        $job = $this->writeRow('meta_questions', ['tenant_id' => $this->tenant->id, 'connection_id' => $this->connection->id, 'kind' => 'connection'])['id'];
        $ask();
        $this->answerAll(ago: 60);
        $this->metaAnswered($job, 'ok', ago: 3);
        $this->assertChannelRefused($ask, self::WAIT);

        $statements = [];
        DB::listen(function ($query) use (&$statements): void {
            $statements[] = $query->sql;
        });
        $this->assertChannelRefused($ask, self::WAIT);
        $at = fn (string $table, string $lock = ''): ?int => array_find_key($statements,
            fn (string $sql): bool => str_contains($sql, $table) && str_contains($sql, $lock));
        $this->assertLessThan($at('"meta_questions"'), $at('"whatsapp_accounts"', 'for no key update'));
    }

    /** C5: a button, because somebody may have removed the app on purpose. */
    public function test_asking_meta_to_deliver_to_us_again(): void
    {
        $ask = fn () => $this->questions->subscribe($this->actor, $this->tenant, $this->connection->id);
        $this->assertChannelRefused($ask, 'Connect the account and the number first.');
        $this->connectIt($this->actor, $this->account);
        $this->assertChannelRefused($ask, self::WAIT); // Connecting has asked for it already.
        $this->answerAll(ago: 60);
        $before = $this->lastEvent();
        $ask();
        $this->assertSame('subscribe', $this->newest()->kind);
        $this->assertOneEvent($before, 'whatsapp_account.subscribed', $this->tenant->id, []);
    }

    public function test_a_connection_that_is_over_is_not_asked_about(): void
    {
        app(ChannelService::class)->endConnection($this->actor, $this->tenant, $this->connection->id);
        $this->assertChannelRefused(fn () => $this->questions->test($this->actor, $this->tenant, $this->connection->id), 'This connection has ended.');
    }

    // --- Registering a number (R) ---

    private function newNumber(): ChannelNumber
    {
        $this->connectIt($this->actor, $this->account);
        $number = $this->number($this->actor, $this->tenant, $this->account);
        $this->metaLists($this->account, $number->external_id, ['registered' => false, 'status' => 'PENDING']);

        return $number;
    }

    /** R2, D-CM-49: for the worker alone, and this login cannot read it again. */
    public function test_a_pin_goes_in_sealed(): void
    {
        $number = $this->newNumber();
        $bound = [];
        DB::listen(function ($query) use (&$bound): void {
            $bound[] = $query->bindings;
        });
        $before = $this->lastEvent();
        $this->questions->register($this->actor, $this->tenant, $number->id, " 482915\n");
        $question = $this->newest();
        $this->assertSame(['register', $number->id, $this->connection->id], [$question->kind, $question->channel_account_id, $question->connection_id]);
        $this->assertOneEvent($before, 'channel_number.registration_asked', $this->tenant->id, []);
        $this->assertStringNotContainsString('482915', json_encode($bound));

        $sealed = collect($bound)->flatten()->first(fn ($value): bool => is_string($value) && preg_match('/\A[0-9a-f]{108}\z/', $value) === 1);
        $this->assertSame('482915', sodium_crypto_box_seal_open(sodium_hex2bin($sealed), $this->testKeyPair('worker')));
        $this->assertFalse(sodium_crypto_box_seal_open(sodium_hex2bin($sealed), $this->testKeyPair('ingress')));
        try {
            DB::transaction(fn () => DB::table('meta_questions')->where('id', $question->id)->value('sealed_pin'));
            $this->fail('The panel read a PIN.');
        } catch (QueryException $e) {
            $this->assertSame('42501', (string) $e->getCode());
        }
        $this->assertChannelRefused(fn () => $this->questions->register($this->actor, $this->tenant, $number->id, '482915'), self::WAIT);
    }

    public function test_what_is_no_pin(): void
    {
        $number = $this->newNumber();
        foreach (['', '12345', '1234567', '12345a', '12 3456', '١٢٣٤٥٦', "123456\n7"] as $typed) {
            $this->assertChannelRefused(fn () => $this->questions->register($this->actor, $this->tenant, $number->id, $typed), 'The PIN has 6 digits.', 'value');
        }
    }

    public function test_which_number_can_be_registered(): void
    {
        $register = fn (ChannelNumber $number) => fn () => $this->questions->register($this->actor, $this->tenant, $number->id, '482915');
        $connect = 'Connect the account and the number first.';
        $number = $this->newNumber();
        $early = $this->number($this->actor, $this->tenant, $this->account, 'Early');
        $this->metaLists($this->account, $early->external_id, ['registered' => false]);
        $this->metaLists($this->account, $number->external_id);
        $this->assertChannelRefused($register($number), 'The number is registered.');
        $this->metaLists($this->account, $number->external_id, ['registered' => false]);
        app(ChannelService::class)->disconnect($this->actor, $this->tenant, $number->id);
        $this->assertChannelRefused($register($number), $connect);
        app(ChannelService::class)->suspendAccount($this->superAdmin(), $this->account);
        $this->assertChannelRefused($register($early), $connect);
        app(ChannelService::class)->resumeAccount($this->superAdmin(), $this->account);
        app(ChannelService::class)->endConnection($this->actor, $this->tenant, $this->connection->id);
        $this->assertChannelRefused($register($early), $connect);
    }

    /** FR-1511, R3: Meta would block the number for 72 hours. */
    public function test_ten_tries_in_seventy_two_hours(): void
    {
        $number = $this->newNumber();
        $try = fn (int $hours, string $code = '133005') => $this->writeRow('meta_questions', [
            'tenant_id' => $this->tenant->id, 'connection_id' => $this->connection->id, 'channel_account_id' => $number->id, 'kind' => 'register',
            'asked_by_user_id' => $this->actor->id, 'taken_at' => $this->ago($hours * 3600), 'answered_at' => $this->ago($hours * 3600), 'code' => $code,
        ]);
        $left = fn (): int => MetaQuestionService::tries($this->tenant->id, $number->id)['left'];
        $this->assertSame(10, $left());
        $try(73);
        $this->assertSame(10, $left());
        // One that nobody took is no try.
        $this->metaAnswered($waiting = $try(1)['id'], 'interrupted');
        $this->changeRow('meta_questions', $waiting, ['taken_at' => null]);
        $this->assertSame(10, $left());
        foreach (range(1, 9) as $n) {
            $try($n * 7, $n === 1 ? 'no_answer' : '133005');
        }
        $this->assertSame(1, $left());
        $register = fn () => $this->questions->register($this->actor, $this->tenant, $number->id, '482915');
        $register();
        $this->answerAll(ago: 60, code: '133005');
        $this->assertSame(0, $left());
        $oldest = MetaQuestion::where('kind', 'register')->whereRaw("taken_at > now() - interval '72 hours'")->orderBy('taken_at')->firstOrFail();
        $this->assertChannelRefused($register, 'Meta allows 10 tries in 72 hours, and they are used up. Try again '
            .ChannelStatus::time($oldest->taken_at->addHours(72)).'.');
        // Another number of the same account has tries of its own.
        $this->assertSame(10, MetaQuestionService::tries($this->tenant->id, $this->number($this->actor, $this->tenant, $this->account)->id)['left']);
    }
}
