<?php

namespace App\Support;

use App\Models\LabelRound;
use App\Models\LabelStratum;
use Illuminate\Support\Collection;
use Illuminate\Support\Facades\DB;

/**
 * A round's counts (DE-M1a T1134, FR-1123, FR-1124; contracts/labelling.md D5, E), all from one grouped query over the
 * strata and `decision_label_results`, the one definition of a burst's answer. Counts only: never a share, an average or a
 * figure per person (N2).
 *
 * A burst is labelled when it no longer waits, so `labelled + waiting = sampled`. One that people disagree on is labelled
 * and has no answer yet, so `yes + no + unclear + disagreed = labelled`.
 */
final class LabelCounts
{
    /** E1: the file's columns after the round, always in English and in this order. */
    private const COUNTS = ['population', 'sampled', 'labelled', 'yes', 'no', 'unclear', 'harm', 'waiting', 'disagreed', 'labelled_twice', 'agreed_twice'];

    /** @param  Collection<int, object>  $cells one per stratum and week, in the order of the strata */
    private function __construct(private readonly LabelRound $round, public readonly Collection $cells) {}

    public static function of(LabelRound $round): self
    {
        $order = "array_position(ARRAY['".implode("','", array_keys(LabelStratum::NAMES))."']::text[], c.stratum)";
        $cells = DB::table('label_strata as c')
            ->leftJoin('decision_label_results as r', fn ($join) => $join->on('r.tenant_id', 'c.tenant_id')->on('r.stratum_id', 'c.id'))
            ->where('c.tenant_id', $round->tenant_id)->where('c.round_id', $round->getKey())
            ->groupBy('c.id', 'c.stratum', 'c.week', 'c.population', 'c.sampled')
            ->orderByRaw($order)->orderBy('c.week')
            ->selectRaw(<<<'SQL'
                c.stratum, c.week, c.population, c.sampled,
                count(*) FILTER (WHERE r.state <> 'waiting') AS labelled,
                count(*) FILTER (WHERE r.needs_team = 'yes') AS yes,
                count(*) FILTER (WHERE r.needs_team = 'no') AS no,
                count(*) FILTER (WHERE r.needs_team = 'unclear') AS unclear,
                count(*) FILTER (WHERE r.harm_if_missed) AS harm,
                count(*) FILTER (WHERE r.state = 'waiting') AS waiting,
                count(*) FILTER (WHERE r.state = 'disagreed') AS disagreed,
                count(*) FILTER (WHERE r.labels >= 2) AS labelled_twice,
                count(*) FILTER (WHERE r.labels >= 2 AND r.answers = 1) AS agreed_twice
                SQL)
            ->get();

        return new self($round, $cells);
    }

    public function total(string $count): int
    {
        return (int) $this->cells->sum($count);
    }

    /** @return array<string, array<string, int>> the weeks of each stratum together, in the order of the strata */
    public function perStratum(): array
    {
        return $this->cells->groupBy('stratum')->map(fn (Collection $weeks): array => array_combine(
            self::COUNTS,
            array_map(fn (string $count): int => (int) $weeks->sum($count), self::COUNTS),
        ))->all();
    }

    public function fileName(): string
    {
        return "label-round-{$this->round->number}.csv";
    }

    /** E1, E2: one line per stratum and week, with numbers, days and codes only. */
    public function csv(): string
    {
        $file = fopen('php://temp', 'r+');
        fputcsv($file, ['round', 'group_id', 'first_day', 'last_day', 'stratum', 'week', ...self::COUNTS], escape: '');
        foreach ($this->cells as $cell) {
            fputcsv($file, [
                $this->round->number, $this->round->group_id, $this->round->first_day->format('Y-m-d'), $this->round->last_day->format('Y-m-d'),
                $cell->stratum, $cell->week, ...array_map(fn (string $count): int => (int) $cell->{$count}, self::COUNTS),
            ], escape: '');
        }
        rewind($file);

        return (string) stream_get_contents($file);
    }
}
