<?php

namespace App\Filament\Support;

use App\Models\DecisionLabel;
use App\Support\LabellingGuide;
use Filament\Forms\Components\Radio;
use Filament\Schemas\Components\Utilities\Get;
use Filament\Schemas\Components\Utilities\Set;

/**
 * The four questions of FR-1116, for a label and for a settlement alike (DE-M1a, contracts/labelling.md Q1, Q2). Nothing is
 * chosen in advance. The second question exists only after Yes, and changing the first empties it.
 */
final class LabelQuestions
{
    /** @return list<Radio> */
    public static function fields(): array
    {
        return [
            Radio::make('needs_team')->label(__('Does this need the team?'))->required()->live()
                ->options(self::words(DecisionLabel::NEEDS_TEAM))
                ->afterStateUpdated(fn (Set $set) => $set('harm_if_missed', null)),
            Radio::make('harm_if_missed')->label(__('Would missing it cause harm?'))->required()
                ->options(['yes' => __('Yes'), 'no' => __('No')])
                ->visible(fn (Get $get): bool => $get('needs_team') === 'yes')
                // Q3: what harm means always stands beside its question.
                ->helperText(fn () => LabellingGuide::harm()),
            Radio::make('function')->label(__('What is the writer doing?'))->required()
                ->options(self::words(DecisionLabel::FUNCTIONS)),
            Radio::make('addressee')->label(__('Who should answer?'))->required()
                ->options(self::words(DecisionLabel::ADDRESSEES)),
        ];
    }

    /**
     * @param  array<string, string>  $labels
     * @return array<string, string>
     */
    private static function words(array $labels): array
    {
        return array_map(fn (string $label): string => __($label), $labels);
    }
}
