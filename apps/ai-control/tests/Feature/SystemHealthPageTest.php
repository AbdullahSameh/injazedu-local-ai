<?php

namespace Tests\Feature;

use App\Filament\Pages\SystemHealth;
use App\Models\ModelProfile;
use App\Models\SystemHealthPart;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use LogicException;
use Tests\Feature\Concerns\SeedsSystemHealth;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.2 T1017 (FR-1010, FR-1011, FR-1013, FR-1016–FR-1018, SC-1004, SC-1007; contracts/system-health.md V1–V8). The API
 * writes the report; here it is only shown. Who may open the page is in `PermissionMatrixTest`, by address and by update.
 */
class SystemHealthPageTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsSystemHealth;
    use SignsIn;

    private const ADDRESS = '/admin/injazedu/system-health';

    protected function setUp(): void
    {
        parent::setUp();
        $this->signInAsSuperAdmin();
    }

    private function page(): Testable
    {
        return Livewire::test(SystemHealth::class);
    }

    /** The page's text without its markup, for a line that has several elements. */
    private function text(string $html): string
    {
        return trim(preg_replace('~\s+~u', ' ', html_entity_decode(strip_tags(preg_replace('~<(script|style)\b.*?</\1>~s', '', $html)), ENT_QUOTES)));
    }

    /**
     * Amended by CM-M1 (2026-12-26, 020 FR-1235): the part Messaging, with its notes. Amended by PF-M4a (2026-12-27,
     * 021 FR-1323): the part Webhook address, with its notes.
     */
    public function test_the_parts_are_listed_in_their_order_with_their_words(): void
    {
        $this->healthReport([
            'worker' => ['stopped', [['code' => 'worker_gone']]],
            'scheduler' => ['unknown', [['code' => 'check_failed']]],
            'queues' => ['attention', [
                ['code' => 'tasks_failed', 'queue' => 'default', 'count' => 3],
                ['code' => 'tasks_waiting', 'queue' => 'moderation_classify', 'count' => 5, 'oldest_s' => 1200],
            ]],
            'ingress' => ['working', [
                ['code' => 'channels_open', 'count' => 1],
                ['code' => 'signatures_refused', 'count' => 12],
                ['code' => 'unreadable_refused', 'count' => 2],
                ['code' => 'last_delivery', 'age_s' => 300],
            ]],
            'messaging' => ['attention', [
                ['code' => 'events_waiting', 'count' => 4, 'oldest_s' => 180],
                ['code' => 'sends_unconfirmed', 'count' => 1],
                ['code' => 'accounts_blocked', 'count' => 1],
                ['code' => 'app_secrets_wrong', 'count' => 2],
                ['code' => 'apps_over_limit', 'count' => 3],
                ['code' => 'replies_deferred', 'count' => 4],
            ]],
            'files' => ['stopped', [
                ['code' => 'files_gone'],
                ['code' => 'files_waiting', 'count' => 5, 'oldest_s' => 720],
                ['code' => 'files_lost', 'count' => 6],
                ['code' => 'disk_low'],
            ]],
        ]);

        $page = $this->page()
            ->assertSeeInOrder(['Database', 'Redis', 'Worker', 'AI classifier', 'Scheduler', 'Queues', 'AI model', 'Telegram bot', 'Webhook address', 'Messaging', 'Channel files'])
            ->assertCanSeeTableRecords(SystemHealthPart::all())
            ->assertSee('No process is running. Alerts, question checks and daily jobs are waiting.')
            ->assertSee('This part could not be checked.')
            ->assertSee('Main queue: failed tasks kept for review: 3')
            ->assertSee('Classification: waiting: 5, oldest 20m')
            ->assertSee('Channels open: 1')
            ->assertSee('Refused in the last hour because the signature was wrong: 12')
            ->assertSee('Refused in the last hour although the signature was right, because it could not be read: 2')
            ->assertSee('Last delivery stored 5 minutes ago')
            ->assertSee('Channel messages waiting to be processed: 4, oldest 3m')
            ->assertSee('Replies not confirmed in the last 24 hours: 1')
            // Amended by CM-M2 (2026-12-30), 023 Panel S3.
            ->assertSee('WhatsApp accounts blocked by Meta: 1')
            ->assertSee('Meta apps whose secret Meta does not accept: 2')
            ->assertSee('Meta apps over their limit: 3')
            ->assertSee("Replies that wait because of WhatsApp's limits: 4")
            ->assertSee('No process is running. Files of customers are waiting.')
            ->assertSee('Files waiting: 5, oldest 12m')
            ->assertSee('Files that could not be fetched in the last 7 days: 6')
            ->assertSee('The disk is nearly full. Files wait, messages do not.');
        foreach (['database' => 'Working', 'worker' => 'Stopped', 'scheduler' => 'Unknown', 'queues' => 'Needs attention'] as $part => $word) {
            $page->assertTableColumnFormattedStateSet('state', $word, SystemHealthPart::find($part));
        }
        foreach (['database' => 'success', 'worker' => 'danger', 'scheduler' => 'gray', 'queues' => 'warning'] as $part => $color) {
            $page->assertTableColumnExists('state', fn ($column): bool => $column->getColor($column->getState()) === $color, SystemHealthPart::find($part));
        }
    }

    public function test_the_top_line_is_the_worst_word_and_never_working_while_a_part_is_unknown(): void
    {
        foreach ([
            [[], 'Working'],
            [['classifier' => ['unknown', [['code' => 'redis_unreachable']]]], 'Unknown'],
            [['classifier' => ['unknown'], 'queues' => ['attention']], 'Needs attention'],
            [['classifier' => ['unknown'], 'queues' => ['attention'], 'redis' => ['stopped']], 'Stopped'],
        ] as [$parts, $word]) {
            $this->healthReport($parts, age: 5);
            $this->assertStringContainsString("{$word} checked 5 seconds ago", $this->text($this->page()->html()));
        }
    }

    public function test_an_expired_report_says_since_when_and_lists_no_part(): void
    {
        $this->healthReport(['redis' => ['stopped', [['code' => 'no_answer']]]], age: 91);
        $time = SystemHealthPart::first()->checked_at->timezone('Asia/Riyadh')->format('Y-m-d H:i');

        $this->page()
            ->assertSee("No report since {$time}")
            ->assertCanNotSeeTableRecords(SystemHealthPart::all())
            ->assertCountTableRecords(0)
            ->assertDontSee('Working')
            ->assertDontSee('Stopped')
            ->assertDontSee('It does not answer.')
            ->assertSee('HEALTH_RECORD_INTERVAL_S');
    }

    public function test_an_empty_table_says_that_there_is_no_report_yet(): void
    {
        $this->emptyHealthReport();

        $this->page()->assertSee('No report yet')->assertDontSee('No report since')->assertDontSee('Working')
            ->assertSee('HEALTH_RECORD_INTERVAL_S');
    }

    public function test_a_part_the_api_stopped_reporting_is_not_listed(): void
    {
        $this->healthReport();
        $this->healthPart('backups', 'stopped', age: 30);

        $this->page()->assertCountTableRecords(count(self::PARTS))->assertDontSee('backups')->assertDontSee('Stopped');
    }

    public function test_a_part_or_code_this_panel_does_not_know_is_shown_as_its_code(): void
    {
        $this->healthReport(['redis' => ['attention', [['code' => 'memory_full', 'count' => 2]]], 'backups' => ['working']]);

        $this->page()->assertSeeInOrder(['Telegram bot', 'backups'])->assertSee('memory_full');
    }

    public function test_groups_without_admin_rights_link_to_groups_only_where_they_can_be_opened(): void
    {
        $this->healthReport(['telegram' => ['attention', [['code' => 'not_admin', 'count' => 2]]]]);
        $sentence = 'Groups where the bot is not an administrator: 2';
        $link = fn (string $html): bool => preg_match('~<a [^>]*href="[^"]*/telegram-chats"[^>]*>\s*'.preg_quote($sentence, '~').'~', $html) === 1;

        $this->assertTrue($link($this->get(self::ADDRESS)->assertOk()->getContent()));

        // The other organisation has no Telegram groups to open.
        $other = $this->get('/admin/leakage-two/system-health')->assertOk()->assertSee($sentence)->getContent();
        $this->assertFalse($link($other));
    }

    public function test_the_model_line_names_the_active_moderation_model(): void
    {
        $this->healthReport();
        ModelProfile::query()->where('role', 'moderation')->delete();
        $this->page()->assertSee('No moderation model is active.');

        ModelProfile::create([
            'name' => 'health-probe-profile', 'provider' => 'ollama', 'base_url' => 'http://unused.invalid', 'model' => 'none',
            'role' => 'moderation', 'params' => [], 'is_active' => true,
        ]);
        $this->page()->assertSee("Active moderation model: \u{2068}health-probe-profile\u{2069}")->assertDontSee('unused.invalid');
    }

    public function test_the_page_refreshes_itself_and_shows_the_new_report(): void
    {
        $this->healthReport();
        $page = $this->page()->assertSeeHtml('wire:poll.15s');

        $this->healthReport(['model' => ['stopped', [['code' => 'model_silent']]]]);
        $page->call('$refresh')->assertSee('The model does not answer. New messages wait to be classified.');
        $this->assertStringContainsString('Stopped checked', $this->text($page->html()));
    }

    public function test_the_page_has_no_action(): void
    {
        $this->healthReport();
        $page = $this->page()->instance();

        $this->assertSame([], $page->getCachedHeaderActions());
        $this->assertSame([], $page->getTable()->getFlatActions());
        $this->assertSame([], $page->getTable()->getFlatBulkActions());
    }

    public function test_the_model_refuses_every_write(): void
    {
        $this->healthReport();
        $part = SystemHealthPart::find('redis');
        foreach ([
            fn () => SystemHealthPart::forceCreate(['part' => 'made_up', 'state' => 'working']),
            fn () => $part->forceFill(['state' => 'stopped'])->save(),
            fn () => $part->delete(),
        ] as $write) {
            try {
                $write();
                $this->fail('A write was accepted.');
            } catch (LogicException $e) {
                $this->assertSame('system_health is read-only in the panel', $e->getMessage());
            }
        }
    }
}
