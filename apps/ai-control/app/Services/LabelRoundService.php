<?php

namespace App\Services;

use App\Models\LabelRound;
use App\Models\TelegramChat;
use App\Models\Tenant;
use App\Models\User;
use App\Support\Audit;
use App\Support\LabellingGuide;
use App\Support\OrganisationAccess;
use App\Support\Permission;
use Illuminate\Database\UniqueConstraintViolationException;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;

/**
 * Starting and closing a label round (DE-M1a T1121, T1134; FR-1101…FR-1104, FR-1125; contracts/labelling.md D1, D4). The
 * panel only asks for a round: it stores the settings and a seed, and the job `label_rounds` draws. Each change writes its
 * audit event, with the round's number alone, in the same transaction.
 */
final class LabelRoundService
{
    /** FR-1101. The form shows these, and `start()` checks them again. */
    public const SIZES = [50, 200];

    public const TWICE = [0, 50];

    public const WEEKS = [1, 4];

    /** Policy D′ (FR-1104): what "needs the team" means in this milestone. */
    private const POLICY = 'D_prime';

    /** Exactly what a JavaScript number and a `bigint` both hold. */
    private const MAX_SEED = 2 ** 53 - 1;

    /** The latest day a round may end on, in Riyadh: a full day has passed after it, so replies have had time (EC-10). */
    public static function latestDay(): string
    {
        return Carbon::now('Asia/Riyadh')->subDays(2)->toDateString();
    }

    public function start(
        User $actor,
        Tenant $tenant,
        int $groupId,
        string $lastDay,
        int $weeks,
        int $sizeOpen,
        int $sizeDeclined,
        int $twiceEach,
    ): LabelRound {
        $this->checkSettings($groupId, $lastDay, $weeks, [$sizeOpen, $sizeDeclined], $twiceEach);

        try {
            return DB::transaction(function () use ($actor, $tenant, $groupId, $lastDay, $weeks, $sizeOpen, $sizeDeclined, $twiceEach): LabelRound {
                $this->checkActor($actor, $tenant);

                $round = new LabelRound;
                $round->tenant_id = $tenant->getKey();
                $round->number = 1 + (int) LabelRound::where('tenant_id', $tenant->getKey())->max('number');
                $round->group_id = $groupId;
                $round->last_day = $lastDay;
                $round->first_day = Carbon::parse($lastDay)->subDays(7 * $weeks - 1)->toDateString();
                $round->size_open = $sizeOpen;
                $round->size_declined = $sizeDeclined;
                $round->twice_each = $twiceEach;
                $round->policy = self::POLICY;
                $round->guide_version = LabellingGuide::VERSION;
                $round->seed = random_int(1, self::MAX_SEED);
                $round->requested_by_user_id = $actor->getKey();
                $round->saveOrFail();
                $this->record('label_round.started', $round, $actor);

                return $round->refresh();
            });
        } catch (UniqueConstraintViolationException) {
            // `uq_label_round_open`, or two people who took the same number at once: either way one round is open.
            throw new LabelRefused(__('A round is already open. Close it first.'));
        }
    }

    /**
     * D4: a closed round takes no label and no settlement, and does not reopen. A waiting one is never drawn. The update
     * waits for a label that is being saved, because `LabelService` holds the round while it writes.
     */
    public function close(User $actor, Tenant $tenant, int $number): void
    {
        DB::transaction(function () use ($actor, $tenant, $number): void {
            $this->checkActor($actor, $tenant);
            $round = LabelRound::where('tenant_id', $tenant->getKey())->where('number', $number)->first();
            $closed = $round === null ? 0 : LabelRound::whereKey($round->getKey())->whereIn('status', LabelRound::OPEN)
                ->update(['status' => 'closed', 'closed_at' => now(), 'closed_by_user_id' => $actor->getKey()]);
            if ($closed === 0) {
                throw new LabelRefused(__('This round is not open.'));
            }
            $this->record('label_round.closed', $round, $actor);
        });
    }

    /** @param  list<int>  $sizes */
    private function checkSettings(int $groupId, string $lastDay, int $weeks, array $sizes, int $twiceEach): void
    {
        $within = fn (int $value, array $limits): bool => $value >= $limits[0] && $value <= $limits[1];
        $day = Carbon::hasFormat($lastDay, 'Y-m-d') ? $lastDay : null;
        if ($day !== null && $day > self::latestDay()) {
            throw new LabelRefused(__('The last day must be at least one full day ago, so that replies have had time.'));
        }
        if ($day === null
            || ! $within($weeks, self::WEEKS)
            || ! $within($sizes[0], self::SIZES) || ! $within($sizes[1], self::SIZES)
            || ! $within($twiceEach, self::TWICE)
            || ! TelegramChat::query()->whereKey($groupId)->where('is_monitored', true)->exists()) {
            throw new LabelRefused(__('These settings are not allowed.'));
        }
    }

    private function checkActor(User $actor, Tenant $tenant): void
    {
        if (! OrganisationAccess::availableTo($tenant, 'labelling')
            || ! in_array(Permission::LabelRoundsManage->value, $actor->capabilitiesNow($tenant), true)) {
            throw new LabelRefused(__('You cannot manage label rounds here.'));
        }
    }

    private function record(string $action, LabelRound $round, User $actor): void
    {
        Audit::record($action, $round->tenant_id, $actor, 'user', 'label_round', $round->getKey(), ['number' => $round->number]);
    }
}
