<?php

namespace Tests\Feature;

use App\Models\ChannelNumber;
use App\Models\LabelRound;
use App\Models\MetaApp;
use App\Models\Moderator;
use App\Models\TelegramChat;
use App\Models\TelegramUser;
use App\Models\Tenant;
use App\Models\TenantRole;
use App\Models\User;
use App\Services\ChannelService;
use App\Services\MetaAppService;
use App\Services\SecretService;
use Filament\Navigation\NavigationManager;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Tests\Feature\Concerns\SeedsAuditEvents;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsChannelStatus;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Feature\Concerns\SeedsLabelRounds;
use Tests\Feature\Concerns\SeedsSystemHealth;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.1 T963 (the risk table in research.md §3): the one panel must not get slower.
 *
 * Every index screen of `/admin` costs a fixed number of queries more than before this milestone
 * (T901's baseline, research.md §4), and the cost does not grow with the rows on the page.
 *
 * The plan said six. Measured on 2026-12-21, the fixed cost is twelve on the cheapest page (alert-rules, which
 * made two queries before): the organisation's context (set, read twice, reset), the organisation, the
 * membership, the sign-in level, the member's permissions, the permission catalogue, the feature switches and
 * the organisation list. Each is read once per request. The budget is twelve, recorded in research.md §4.
 */
class PanelQueryBudgetTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsAuditEvents;
    use SeedsChannels;
    use SeedsChannelStatus;
    use SeedsInbox;
    use SeedsLabelRounds;
    use SeedsSystemHealth;
    use SignsIn;

    /** Queries of one page load before PF-M3.1 (research.md §4, T901). */
    private const BASELINE = [
        'alert-rules' => 2,
        'alerts' => 8,
        'classification-accuracy' => 60,
        'incidents' => 48,
        'live-attention-queue' => 30,
        'model-profiles' => 12,
        'moderators' => 14,
        'possible-violations' => 16,
        'telegram-chats' => 18,
        'users' => 40,
    ];

    private const EXTRA = 12;

    /** PF-M3.2 T1031 (FR-1028, D-PF-95): the queries of each new screen, everything included, as measured on 2026-12-24.
     *  Amended by CM-M2 (2026-12-30), 023 P7: the menu is counted too, here and below, with the one query for its red number (R4). */
    private const NEW = ['system-health' => 15, 'system-audit-history' => 20, 'audit-history' => 19];

    /** DE-M1a T1136 (FR-1134): the three labelling screens, everything included, as measured on 2026-12-25. */
    private const LABELLING = ['labelling' => 19, 'label-rounds' => 16, 'label-rounds/1' => 19];

    /**
     * PF-M4b T1449 (SC-1412): the channel screens, everything included, as measured on 2026-12-28. Amended by CM-M2 (2026-12-30),
     * 023 P7: Channels has five more (the questions, the answers, Meta's numbers, the people of a day, how much each own app sends), a platform app's
     * page the last of them too, and "Meta apps" two less.
     */
    private const CHANNELS = ['channels' => 30, 'meta-apps' => 16, 'meta-apps/:app' => 24, 'channels/numbers/:number' => 31, 'channels/accounts/:account' => 29];

    /**
     * CM-M3 (FR-1653, SC-1613): the inbox, everything included, as measured on 2027-01-01. Nine are its own: the marks, the labels, the numbers,
     * the order, the rows, the people in them and how many each tab has.
     *
     * Amended by group 6 (2027-01-01, D-CM-94): an open conversation is a part of its own with twelve: its mark, the customer, what they stopped, the
     * people above; the order, one for each of the four kinds of item, the answered messages, the reactions and the people in them.
     *
     * Amended by group 8 (2027-01-02, Together G1): one more for who may assign: the colleagues who can have it.
     *
     * Amended by group 9 (2027-01-02, Page E5): one more for who may reply: whether a reply could leave now.
     */
    private const INBOX = ['inbox?tab=all' => 20, 'inbox?tab=all&conversation=:conversation' => 34];

    private mixed $warmed = null;

    /** Queries of one page load of a screen, as a super admin, who passes every check. */
    private function queriesOf(string $screen): int
    {
        // The first page of a session also writes the audit event for opening an organisation (D8): not a per-page cost.
        $this->warmed ??= $this->get('/admin/injazedu');
        // In a browser each page builds its menu anew. A test would keep the first one, and its red number would cost nothing (CM-M2).
        $this->app->forgetInstance(NavigationManager::class);
        DB::flushQueryLog();
        DB::enableQueryLog();
        $this->get('/admin/injazedu/'.$screen)->assertOk();
        $count = count(DB::getQueryLog());
        DB::disableQueryLog();

        return $count;
    }

    public function test_every_index_screen_stays_within_its_fixed_overhead_of_its_baseline(): void
    {
        $this->signInAsSuperAdmin();

        $over = [];
        foreach (self::BASELINE as $screen => $before) {
            $now = $this->queriesOf($screen);
            if ($now > $before + self::EXTRA) {
                $over[] = "{$screen}: {$now} queries, baseline {$before}, allowed ".($before + self::EXTRA);
            }
        }

        $this->assertSame([], $over);
    }

    public function test_a_member_with_a_role_pays_the_same_fixed_overhead(): void
    {
        $this->signInWith(['telegram_groups.view', 'moderators.view', 'alerts.view']);

        foreach (['telegram-chats' => 18, 'moderators' => 14, 'alerts' => 8] as $screen => $before) {
            $now = $this->queriesOf($screen);
            $this->assertLessThanOrEqual($before + self::EXTRA, $now, "{$screen} made {$now} queries");
        }
    }

    public function test_the_cost_does_not_grow_with_the_rows(): void
    {
        $this->signInAsSuperAdmin();

        $this->get('/admin/injazedu/alert-rules')->assertOk(); // the first page of a session writes an audit event
        $this->addRows(2);
        $few = $this->measureGrowing();
        $this->addRows(7);
        $many = $this->measureGrowing();

        $this->assertSame($few, $many, 'A screen made more queries when it had more rows.');
    }

    /** @return array<string, int> */
    private function measureGrowing(): array
    {
        $counts = [];
        foreach (['users', 'telegram-chats', 'moderators'] as $screen) {
            $counts[$screen] = $this->queriesOf($screen);
        }

        return $counts;
    }

    private function addRows(int $n): void
    {
        for ($i = 0; $i < $n; $i++) {
            User::factory()->create();
            $chat = TelegramChat::forceCreate([
                'chat_id' => -random_int(10_000_000, 2_000_000_000),
                'chat_type' => 'group',
                'title' => 'Budget group '.$i,
                'is_monitored' => true,
                'bot_status' => 'administrator',
            ]);
            $identity = TelegramUser::forceCreate([
                'tg_user_id' => random_int(10_000_000, 2_000_000_000),
                'is_bot' => false,
            ]);
            Moderator::create(['telegram_user_id' => $identity->id, 'display_name' => 'Budget '.$chat->id]);
        }
    }

    public function test_the_new_screens_cost_what_was_measured_and_not_more_with_more_rows(): void
    {
        $this->signInAsSuperAdmin();
        $this->get('/admin/injazedu/alert-rules')->assertOk();
        $measure = function (int $events): array {
            $this->addEvents($events);
            $screens = array_keys(self::NEW);

            return array_combine($screens, array_map($this->queriesOf(...), $screens));
        };
        $this->healthReport();
        $few = $measure(2);
        $many = $measure(12);


        $this->assertSame($few, $many, 'A screen made more queries when it had more rows.');
        foreach (self::NEW as $screen => $measured) {
            $this->assertLessThanOrEqual($measured, $many[$screen], $screen);
        }
    }

    public function test_the_labelling_screens_cost_what_was_measured_and_not_more_with_more_rounds_bursts_and_labels(): void
    {
        $this->shadowLabelTables();
        $this->signInAsSuperAdmin();
        $this->get('/admin/injazedu/alert-rules')->assertOk();
        $round = $this->labelRound('ready', ['group_id' => $this->labelGroup()->id]);
        $this->assertSame(1, $round->number, 'Its address is in the list above.');
        $stratum = $this->labelStratum($round, sampled: 50);
        $measure = function (int $rows) use ($round, $stratum): array {
            $this->addLabelRows($round, $stratum, $rows);
            $screens = array_keys(self::LABELLING);

            return array_combine($screens, array_map($this->queriesOf(...), $screens));
        };
        $few = $measure(2);
        $many = $measure(12);

        $this->assertSame($few, $many, 'A screen made more queries when it had more rows.');
        foreach (self::LABELLING as $screen => $measured) {
            $this->assertLessThanOrEqual($measured, $many[$screen], $screen);
        }
    }

    public function test_the_channel_screens_cost_what_was_measured_and_not_more_with_more_rows(): void
    {
        $superAdmin = $this->signInAsSuperAdmin();
        $this->get('/admin/injazedu/alert-rules')->assertOk();
        $shared = $this->app_(null, $superAdmin, 'Shared app');
        app(MetaAppService::class)->give($superAdmin, $shared, $this->tenant());
        $number = null;
        $measure = function (int $rows) use ($superAdmin, $shared, &$number): array {
            for ($i = 0; $i < $rows; $i++) {
                $added = $this->addChannel($superAdmin, $shared);
                $number ??= $added;
                $this->number($superAdmin, $this->tenant(), $number->account, "Another {$added->id}");
                $this->metaLists($number->account);
            }
            $counts = [];
            foreach (array_keys(self::CHANNELS) as $screen) {
                $counts[$screen] = $this->queriesOf(strtr($screen, [':app' => $shared->id, ':number' => $number->id, ':account' => $number->whatsapp_account_id]));
            }

            return $counts;
        };
        $few = $measure(1);
        $many = $measure(6);

        $this->assertSame($few, $many, 'A screen made more queries when it had more rows.');
        foreach (self::CHANNELS as $screen => $measured) {
            $this->assertLessThanOrEqual($measured, $many[$screen], $screen);
        }
    }

    public function test_the_inbox_costs_what_was_measured_and_not_more_with_more_conversations(): void
    {
        $superAdmin = $this->signInAsSuperAdmin();
        $this->get('/admin/injazedu/alert-rules')->assertOk();
        $number = $this->number($superAdmin, $this->tenant(), $this->connectedAccount($superAdmin, $this->tenant(), $this->app_($this->tenant(), $superAdmin)));
        $measure = function (int $rows) use ($number): array {
            for ($i = 0; $i < $rows; $i++) {
                $this->addMember($this->tenant(), $holder = User::factory()->create());
                $talk = $this->talk($number, holder: $holder);
                $this->replied($talk, $holder, more: ['reply_to_message_id' => $talk['message']]);
                $this->labelled($talk, $holder, "Label {$talk['conversation']}");
                $this->noted($talk, $holder);
                $this->writeRow('conversation_events', ['tenant_id' => $talk['tenant'], 'conversation_id' => $talk['conversation'], 'kind' => 'reopened', 'actor_kind' => 'customer', 'occurred_at' => $this->ago(30)]);
            }

            return array_combine(array_keys(self::INBOX), array_map(
                fn (string $screen): int => $this->queriesOf(strtr($screen, [':conversation' => $talk['conversation']])), array_keys(self::INBOX)));
        };
        $few = $measure(2);
        $many = $measure(12);

        $this->assertSame($few, $many, 'The inbox made more queries when it had more rows.');
        $this->assertSame(self::INBOX, $many);
    }

    /** An own app with its address, both secrets and a former one, a token, an account through two apps, another that waits, and a number. */
    private function addChannel(User $superAdmin, MetaApp $shared): ChannelNumber
    {
        $manager = $this->managerOf($this->tenant());
        $app = $this->app_($this->tenant(), $manager);
        app(SecretService::class)->set($manager, $this->tenant(), $app, bin2hex(random_bytes(8)), leaked: false);
        $token = app(ChannelService::class)->addToken($manager, $this->tenant(), $app->id, bin2hex(random_bytes(8)));
        $account = $this->account($superAdmin, $this->tenant(), $app, token: $token->id);
        app(ChannelService::class)->connect($manager, $this->tenant(), $account->id, $shared->id, null);
        $this->account($manager, $this->tenant(), $shared, 'Waiting');
        $number = $this->number($manager, $this->tenant(), $account);
        $this->metaAnswers($account);
        $this->addressStatus($app->mainAddress->id);
        $this->app_(null, $superAdmin, 'Another shared one');
        app(MetaAppService::class)->give($superAdmin, $shared, $this->anotherTenant());

        return $number;
    }

    private function anotherTenant(): Tenant
    {
        $tenant = Tenant::forceCreate(['slug' => 'budget-'.bin2hex(random_bytes(4)), 'name' => 'Budget', 'is_synthetic' => true, 'default_locale' => 'ar', 'timezone' => 'Asia/Riyadh']);

        return $tenant->refresh();
    }

    /** Closed rounds of other groups, bursts with a context that wait, and bursts that two people read differently. */
    private function addLabelRows(LabelRound $round, int $stratum, int $n): void
    {
        for ($i = 0; $i < $n; $i++) {
            $this->labelRound('closed', ['group_id' => $this->labelGroup()->id]);
            $group = $this->labelGroup();
            $say = fn (string $at) => $this->labelMessage($group, $this->labelPerson(), $at, 'text');
            $this->labelSample($round, $stratum, [$say('2026-12-10 10:00'), $say('2026-12-10 10:01')], [$say('2026-12-10 09:00')], [$say('2026-12-10 09:55')]);
            $disputed = $this->labelSample($round, $stratum, [$say('2026-12-11 10:00')], needed: 2);
            $this->plantLabel($disputed, User::factory()->create(), 'yes', true);
            $this->plantLabel($disputed, User::factory()->create(), 'no');
        }
    }

    /** Events that each name another person, another role and another actor, so a query per row would show. */
    private function addEvents(int $n): void
    {
        for ($i = 0; $i < $n; $i++) {
            $actor = $this->person('Budget actor '.$i);
            $member = $this->person('Budget member '.$i);
            $row = $this->addMember($this->tenant(), $member);
            $role = TenantRole::forceCreate(['tenant_id' => $this->tenant()->id, 'name' => 'Budget role '.bin2hex(random_bytes(4))]);
            $this->event('membership.created', $this->tenant(), $actor, ['user_id' => $member->id, 'role_id' => $role->id], 'membership', $row->id);
            $this->event('role.created', $this->tenant(), $actor, ['added' => ['alerts.view']], 'role', $role->id);
        }
    }
}
