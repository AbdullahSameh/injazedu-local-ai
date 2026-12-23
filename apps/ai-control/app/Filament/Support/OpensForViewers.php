<?php

namespace App\Filament\Support;

use Filament\Schemas\Components\Component;
use Filament\Schemas\Schema;
use Illuminate\Support\Facades\Gate;

/**
 * An edit page that opens for everyone who may see the record, and lets only those who may change it save
 * (PF-M3.1 T933, D-PF-72, X7). Without the change permission the form is read-only, Save is absent, and a forged
 * save is refused with 403. Use it on an `EditRecord` page whose resource lets `canEdit()` follow `canView()`.
 */
trait OpensForViewers
{
    protected function mayChange(): bool
    {
        return Gate::allows('update', $this->getRecord());
    }

    public function form(Schema $schema): Schema
    {
        return parent::form($schema)->disabled(! $this->mayChange());
    }

    protected function getFormActions(): array
    {
        return $this->mayChange() ? parent::getFormActions() : [$this->getCancelFormAction()];
    }

    public function save(bool $shouldRedirect = true, bool $shouldSendSavedNotification = true): void
    {
        abort_unless($this->mayChange(), 403);

        parent::save($shouldRedirect, $shouldSendSavedNotification);
    }

    public function saveFormComponentOnly(Component $component): void
    {
        abort_unless($this->mayChange(), 403);

        parent::saveFormComponentOnly($component);
    }
}
