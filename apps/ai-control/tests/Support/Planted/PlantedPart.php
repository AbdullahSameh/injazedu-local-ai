<?php

namespace Tests\Support\Planted;

use Filament\Actions\Action;
use Livewire\Component;

/** A part of a page that nobody listed (CM-M3 T1719), with an action and a public method. AccessWalkTest plants it to prove the walk fails. */
class PlantedPart extends Component
{
    public function openAction(): Action
    {
        return Action::make('planted_in_a_part');
    }
}
