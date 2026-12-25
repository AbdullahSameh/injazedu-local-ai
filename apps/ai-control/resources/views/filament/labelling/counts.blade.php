{{--
    A round's counts per stratum (DE-M1a, contracts/labelling.md D2, D5): counts and nothing derived from them. `$counts` is an
    `App\Support\LabelCounts`.
--}}
@php
    $columns = [
        'population' => __('In the period'), 'sampled' => __('Drawn'), 'labelled' => __('Labelled'),
        'yes' => __('Yes'), 'no' => __('No'), 'unclear' => __('Not clear'), 'harm' => __('Harm if missed'),
    ];
    $rows = $counts->perStratum();
@endphp
<div style="overflow-x: auto;">
    <table style="width: 100%; border-collapse: collapse; font-size: 0.875rem;">
        <thead>
            <tr>
                <th style="text-align: start; padding: 0.5rem;">{{ __('Stratum') }}</th>
                @foreach ($columns as $label)
                    <th style="text-align: start; padding: 0.5rem;">{{ $label }}</th>
                @endforeach
            </tr>
        </thead>
        <tbody>
            @foreach ($rows as $stratum => $count)
                <tr style="border-top: 1px solid var(--gray-200);">
                    <td style="padding: 0.5rem;">{{ __(\App\Models\LabelStratum::NAMES[$stratum]) }}</td>
                    @foreach (array_keys($columns) as $column)
                        <td style="padding: 0.5rem;">{{ $count[$column] }}</td>
                    @endforeach
                </tr>
            @endforeach
            <tr style="border-top: 2px solid var(--gray-300); font-weight: 600;">
                <td style="padding: 0.5rem;">{{ __('Total') }}</td>
                @foreach (array_keys($columns) as $column)
                    <td style="padding: 0.5rem;">{{ $counts->total($column) }}</td>
                @endforeach
            </tr>
        </tbody>
    </table>
</div>
