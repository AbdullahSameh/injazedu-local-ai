<?php

namespace App\Filament\Pages\Concerns;

use Filament\Actions\Action;
use Filament\Support\Enums\Size;

/**
 * A page whose rows have buttons without being a table (PF-M4b): each button is one of the page's actions, with the row's id
 * as its argument. The id comes back from the browser, so every act looks the row up again.
 */
trait HoldsRowActions
{
    /** @return list<Action> */
    abstract protected function rowActions(): array;

    /** Filament calls it by its name, before it looks for an action. */
    protected function cacheHoldsRowActions(): void
    {
        foreach ($this->rowActions() as $action) {
            $this->cacheAction($action);
        }
    }

    /**
     * N2: which actions are open comes back from the browser as well, and Filament draws the question of any that is named,
     * also of one that this person may not do. So no answer leaves with such a one. Livewire calls it by its name, for every
     * answer; an exception here is the whole answer.
     */
    public function dehydrateHoldsRowActions(): void
    {
        foreach ($this->getMountedActions() as $action) {
            abort_if($action->isDisabled(), 403);
        }
    }

    /** For a view: the button of one row. Only a called action writes its arguments into the button; `arguments()` does not. */
    protected function button(string $name, array $arguments = [], bool $asLink = true): Action
    {
        $button = ($this->cachedActions[$name])($arguments);

        return $asLink ? $button->link()->size(Size::Small) : $button->size(Size::Small);
    }
}
