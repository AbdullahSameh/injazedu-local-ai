<?php

namespace Tests\Support\Planted;

use Filament\Pages\Page;

/** A page nobody listed, with a public method nobody listed. AccessWalkTest plants it to prove the walk fails. */
class PlantedPage extends Page
{
    public function exportEverything(): void {}
}
