<?php

namespace App\Services;

use App\Models\DecisionLabel;
use App\Models\LabelRound;
use App\Models\LabelSample;
use App\Models\Tenant;
use App\Models\User;
use App\Support\OrganisationAccess;
use App\Support\Permission;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Support\Facades\DB;
use InvalidArgumentException;

/**
 * Which burst a person labels next, and the rows they write (DE-M1a T1129, T1133; FR-1113, FR-1117, FR-1118, FR-1120,
 * FR-1122; contracts/labelling.md V, D3). A label is always a new row: the newest one of a person counts. Every write holds the round
 * for sharing, so a round that is being closed takes none.
 *
 * Whether a burst still waits comes from `decision_label_results`, the one definition (FR-1121). Nothing here reads a
 * stratum, an item, an incident or a model's answer (B6).
 */
final class LabelService
{
    /** The organisation's round that takes labels now, if there is one. */
    public function readyRound(Tenant $tenant): ?LabelRound
    {
        return $this->ready($tenant)->first();
    }

    /** V1, V2: a burst that still waits and that this person has not labelled, in this person's own order. */
    public function next(User $user, LabelRound $round): ?LabelSample
    {
        return $this->inRound($round)
            ->where('r.state', 'waiting')
            ->whereNotExists(fn ($labels) => $labels->from('decision_labels as l')->whereColumn('l.tenant_id', 's.tenant_id')
                ->whereColumn('l.sample_id', 's.id')->where('l.kind', 'label')->where('l.labeller_user_id', $user->getKey()))
            ->orderByRaw("md5(?::text || ':' || s.id::text || ':' || ?::text)", [$round->seed, $user->getKey()])
            ->first();
    }

    /** A burst of this round by its id, or null for any other id (X3). */
    public function sample(LabelRound $round, ?int $id): ?LabelSample
    {
        return $id === null ? null : LabelSample::where('tenant_id', $round->tenant_id)->where('round_id', $round->getKey())->find($id);
    }

    /**
     * FR-1120: how many bursts this person has labelled in the round, and how many still need a label from anyone.
     *
     * @return array{mine: int, waiting: int}
     */
    public function progress(User $user, LabelRound $round): array
    {
        $row = DB::table('decision_label_results as r')
            ->where('r.tenant_id', $round->tenant_id)->where('r.round_id', $round->getKey())
            ->selectRaw("count(*) FILTER (WHERE r.state = 'waiting') AS waiting")
            ->selectRaw('count(*) FILTER (WHERE EXISTS (SELECT FROM decision_labels l WHERE l.tenant_id = r.tenant_id AND l.sample_id = r.sample_id'
                ." AND l.kind = 'label' AND l.labeller_user_id = ?)) AS mine", [$user->getKey()])
            ->first();

        return ['mine' => (int) $row->mine, 'waiting' => (int) $row->waiting];
    }

    /** V4: this person's newest label in the round, unless its burst was settled. */
    public function correctable(User $user, LabelRound $round): ?DecisionLabel
    {
        $newest = DecisionLabel::query()->from('decision_labels as l')
            ->join('decision_label_results as r', fn ($join) => $join->on('r.tenant_id', 'l.tenant_id')->on('r.sample_id', 'l.sample_id'))
            ->where('l.tenant_id', $round->tenant_id)->where('r.round_id', $round->getKey())
            ->where('l.kind', 'label')->where('l.labeller_user_id', $user->getKey())
            ->orderByDesc('l.id')->first(['l.*', 'r.state']);

        return $newest === null || $newest->state === 'settled' ? null : $newest;
    }

    /**
     * V3, V5: one more row. Refused when the burst is not in the ready round, whatever the reason (X3), or was settled.
     *
     * @param  array{needs_team: string, harm_if_missed?: ?string, function: string, addressee: string}  $answers
     */
    public function save(User $user, Tenant $tenant, int $sampleId, array $answers): void
    {
        DB::transaction(function () use ($user, $tenant, $sampleId, $answers): void {
            $this->checkActor($user, $tenant, Permission::LabelsCreate);
            $round = $this->ready($tenant)->sharedLock()->first();
            $sample = $round === null ? null : $this->sample($round, $sampleId);
            if ($sample === null) {
                throw new LabelRefused(__('The round was closed. Your label was not saved.'));
            }
            if ($this->stateOf($sample) === 'settled') {
                // It does not say why: that two people disagreed is a hint (FR-1115).
                throw new LabelRefused(__('These messages need no label any more. Your label was not saved.'));
            }
            $this->write($user, $sample, 'label', $answers);
        });
    }

    /**
     * D3: a manager's decision on a burst that people read differently. It is a row of its own kind: both labels stay. The
     * round is locked, so of two managers at once the second is told that the disagreement is no longer open.
     *
     * @param  array{needs_team: string, harm_if_missed?: ?string, function: string, addressee: string}  $answers
     */
    public function settle(User $user, Tenant $tenant, int $sampleId, array $answers): void
    {
        DB::transaction(function () use ($user, $tenant, $sampleId, $answers): void {
            $this->checkActor($user, $tenant, Permission::LabelRoundsManage);
            $round = $this->ready($tenant)->lockForUpdate()->first();
            $sample = $round === null ? null : $this->sample($round, $sampleId);
            if ($sample === null || $this->stateOf($sample) !== 'disagreed') {
                throw new LabelRefused(__('This disagreement is no longer open. Nothing was saved.'));
            }
            $this->write($user, $sample, 'settlement', $answers);
        });
    }

    /** The bursts of a round that people read differently and nobody has settled, for the round's page. */
    public function disagreements(LabelRound $round): Builder
    {
        return LabelSample::where('tenant_id', $round->tenant_id)->where('round_id', $round->getKey())
            ->whereIn('id', DB::table('decision_label_results')->select('sample_id')
                ->where('tenant_id', $round->tenant_id)->where('round_id', $round->getKey())->where('state', 'disagreed'))
            ->orderBy('id');
    }

    /**
     * The labels of some bursts, each person's newest, without the person (D3). Their order is random and stays the same,
     * so nobody can tell who wrote "Label A".
     *
     * @param  iterable<LabelSample>  $samples
     * @return array<int, list<DecisionLabel>> by the sample's id
     */
    public function labelsOf(LabelRound $round, iterable $samples): array
    {
        $ids = collect($samples)->map->getKey()->all();
        $newest = DB::table('decision_labels')->selectRaw('max(id)')->where('tenant_id', $round->tenant_id)->where('kind', 'label')
            ->whereIn('sample_id', $ids)->groupBy('sample_id', 'labeller_user_id');

        return DecisionLabel::query()->whereIn('id', $newest)->orderByRaw("md5(?::text || ':' || id::text)", [$round->seed])
            ->get(['id', 'sample_id', 'needs_team', 'harm_if_missed', 'function', 'addressee'])
            ->groupBy('sample_id')->map(fn ($labels): array => $labels->all())->all();
    }

    private function ready(Tenant $tenant): Builder
    {
        return LabelRound::where('tenant_id', $tenant->getKey())->where('status', 'ready');
    }

    /** @return Builder<LabelSample> the round's bursts as `s`, with their result as `r` */
    private function inRound(LabelRound $round): Builder
    {
        return LabelSample::query()->from('label_samples as s')->select('s.*')
            ->join('decision_label_results as r', fn ($join) => $join->on('r.tenant_id', 's.tenant_id')->on('r.sample_id', 's.id'))
            ->where('s.tenant_id', $round->tenant_id)->where('s.round_id', $round->getKey());
    }

    private function stateOf(LabelSample $sample): string
    {
        return DB::table('decision_label_results')->where('tenant_id', $sample->tenant_id)->where('sample_id', $sample->getKey())->value('state');
    }

    private function checkActor(User $user, Tenant $tenant, Permission $permission): void
    {
        if (! OrganisationAccess::availableTo($tenant, 'labelling')
            || ! in_array($permission->value, $user->capabilitiesNow($tenant), true)) {
            throw new LabelRefused(__('You cannot label messages here.'));
        }
    }

    /** @param  array<string, mixed>  $answers */
    private function write(User $user, LabelSample $sample, string $kind, array $answers): void
    {
        $needsTeam = $answers['needs_team'] ?? null;
        $harm = $answers['harm_if_missed'] ?? null;
        // The form asks and checks all of this in words first. The database refuses it a third time.
        if (! isset(DecisionLabel::NEEDS_TEAM[$needsTeam], DecisionLabel::FUNCTIONS[$answers['function'] ?? ''], DecisionLabel::ADDRESSEES[$answers['addressee'] ?? ''])
            || ($needsTeam === 'yes' && ! in_array($harm, ['yes', 'no'], true))) {
            throw new InvalidArgumentException('Incomplete label.');
        }

        $label = new DecisionLabel;
        $label->tenant_id = $sample->tenant_id;
        $label->sample_id = $sample->getKey();
        $label->kind = $kind;
        $label->needs_team = $needsTeam;
        $label->harm_if_missed = $needsTeam === 'yes' ? $harm === 'yes' : null;
        $label->function = $answers['function'];
        $label->addressee = $answers['addressee'];
        $label->labeller_user_id = $user->getKey();
        $label->saveOrFail();
    }
}
