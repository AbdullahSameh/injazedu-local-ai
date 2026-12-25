<?php

namespace Tests\Feature\Concerns;

use App\Models\LabelRound;
use App\Models\LabelSample;
use App\Models\TelegramChat;
use App\Models\TelegramMessage;
use App\Models\TelegramUser;
use App\Models\User;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;

/**
 * Label rounds for the panel's tests (DE-M1a). `ai_control` may only read what the sampler writes, so the strata, the
 * samples and the labels on them live in temporary copies, as `SeedsSystemHealth` does it: the same columns and checks, and
 * the real view's own definition over them. They go with the test's transaction. Privileges are tested in Python.
 */
trait SeedsLabelRounds
{
    private int $nextMessageNumber = 1000;

    protected function shadowLabelTables(): void
    {
        // Read first: once the copies stand in front, PostgreSQL writes the real names with their schema.
        $view = DB::selectOne("SELECT pg_get_viewdef('public.decision_label_results'::regclass) AS sql")->sql;
        foreach (['label_strata', 'label_samples', 'decision_labels'] as $table) {
            DB::statement("CREATE TEMP TABLE {$table} (LIKE public.{$table} INCLUDING ALL)");
        }
        DB::statement("CREATE TEMP VIEW decision_label_results AS {$view}");
    }

    protected function labelGroup(array $attributes = []): TelegramChat
    {
        return TelegramChat::forceCreate([
            'chat_id' => -random_int(10_000_000, 2_000_000_000),
            'chat_type' => 'supergroup',
            'title' => 'Label group',
            'is_monitored' => true,
            'bot_status' => 'administrator',
            ...$attributes,
        ]);
    }

    /** A round in a state, with the facts that state needs. */
    protected function labelRound(string $status = 'ready', array $attributes = []): LabelRound
    {
        $tenant = $attributes['tenant_id'] ?? $this->tenant()->id;
        $drawn = ['rule_version' => 1, 'burst_gap_s' => 90, 'without_text' => 0, 'acknowledgements' => 0, 'drawn_at' => now()];
        $user = $attributes['requested_by_user_id'] ?? User::factory()->create()->id;

        return LabelRound::forceCreate([
            'tenant_id' => $tenant,
            'number' => 1 + (int) LabelRound::where('tenant_id', $tenant)->max('number'),
            'group_id' => $attributes['group_id'] ?? 1,
            'first_day' => '2026-11-26', 'last_day' => '2026-12-23',
            'size_open' => 100, 'size_declined' => 100, 'twice_each' => 20,
            'policy' => 'D_prime', 'guide_version' => 1, 'seed' => 42,
            'requested_by_user_id' => $user,
            'status' => $status,
            ...($status === 'ready' ? $drawn : []),
            ...($status === 'failed' ? ['failure' => 'error'] : []),
            ...($status === 'closed' ? [...$drawn, 'closed_at' => now(), 'closed_by_user_id' => $user] : []),
            ...$attributes,
        ])->refresh();
    }

    protected function labelPerson(array $attributes = []): TelegramUser
    {
        return TelegramUser::forceCreate(['tg_user_id' => random_int(10_000_000, 2_000_000_000), 'is_bot' => false, ...$attributes]);
    }

    protected function labelMessage(TelegramChat $chat, ?TelegramUser $sender, string $at, ?string $text, array $attributes = []): TelegramMessage
    {
        return TelegramMessage::forceCreate([
            'telegram_chat_id' => $chat->id,
            'message_id' => $this->nextMessageNumber++,
            'telegram_user_id' => $sender?->id,
            'sent_at' => Carbon::parse($at),
            'is_service' => false,
            'entity_flags' => [],
            'original_text' => $text,
            'normalized_text' => $text,
            'is_from_moderator' => false,
            'source_update_id' => DB::table('telegram_updates')->insertGetId([
                'bot_id' => random_int(10_000_000, 2_000_000_000), 'update_id' => random_int(10_000_000, 2_000_000_000),
                'update_type' => 'message', 'chat_id' => $chat->chat_id, 'payload' => '{}', 'received_at' => now(),
            ]),
            ...$attributes,
        ]);
    }

    /** One stratum in one week. N defaults to n. */
    protected function labelStratum(LabelRound $round, string $stratum = 'open_rest', int $week = 1, int $sampled = 1, ?int $population = null): int
    {
        return DB::table('label_strata')->insertGetId([
            'tenant_id' => $round->tenant_id, 'round_id' => $round->id, 'stratum' => $stratum, 'week' => $week,
            'sampled' => $sampled, 'population' => $population ?? $sampled,
        ]);
    }

    /**
     * One drawn burst.
     *
     * @param  list<TelegramMessage>  $burst
     * @param  list<TelegramMessage>  $repliedTo
     * @param  list<TelegramMessage>  $earlier
     */
    protected function labelSample(LabelRound $round, int $stratumId, array $burst, array $repliedTo = [], array $earlier = [], int $needed = 1): LabelSample
    {
        $ids = fn (array $messages): string => '{'.implode(',', array_map(fn (TelegramMessage $m): int => $m->id, $messages)).'}';

        return LabelSample::findOrFail(DB::table('label_samples')->insertGetId([
            'tenant_id' => $round->tenant_id, 'round_id' => $round->id, 'stratum_id' => $stratumId,
            'subject_type' => 'telegram_burst', 'subject_id' => $burst[0]->id,
            'message_ids' => $ids($burst), 'replied_to_ids' => $ids($repliedTo), 'earlier_ids' => $ids($earlier),
            'labels_needed' => $needed,
        ]));
    }

    /** A label or a settlement, written past the service. */
    protected function plantLabel(LabelSample $sample, User $by, string $needsTeam = 'no', ?bool $harm = null, array $attributes = []): int
    {
        return DB::table('decision_labels')->insertGetId([
            'tenant_id' => $sample->tenant_id, 'sample_id' => $sample->id, 'kind' => 'label',
            'needs_team' => $needsTeam, 'harm_if_missed' => $needsTeam === 'yes' ? ($harm ?? false) : null,
            'function' => 'asking', 'addressee' => 'the_team', 'labeller_user_id' => $by->id,
            ...$attributes,
        ]);
    }
}
