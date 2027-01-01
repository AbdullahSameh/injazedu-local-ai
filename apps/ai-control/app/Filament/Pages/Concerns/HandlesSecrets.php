<?php

namespace App\Filament\Pages\Concerns;

use App\Services\ChannelRefused;
use Filament\Actions\Action;
use Filament\Forms\Components\TextInput;
use Filament\Notifications\Notification;
use Illuminate\Validation\ValidationException;

/**
 * A page with forms for secrets (PF-M4b FR-1414, FR-1415, FR-1420; specs/022 contracts/channels-panel.md S, research F116; the
 * PIN of a number, CM-M2 FR-1510).
 *
 * A typed value travels from the browser once, to the service, and never back: every secret's field is called `value`, and the
 * page empties each `value` before Livewire writes its state into the answer, whatever happened in the request. So a form
 * with a secret has no field that asks the server while the person types.
 */
trait HandlesSecrets
{
    private const SECRET_FIELD = 'value';

    /** S2: the last step before the page's state goes into the answer. Livewire calls it by its name. */
    public function dehydrateHandlesSecrets(): void
    {
        foreach (array_keys($this->mountedActions ?? []) as $index) {
            if (isset($this->mountedActions[$index]['data'][self::SECRET_FIELD])) {
                $this->mountedActions[$index]['data'][self::SECRET_FIELD] = null;
            }
        }
    }

    /** S1. */
    protected static function secretField(string $label): TextInput
    {
        return TextInput::make(self::SECRET_FIELD)->label($label)->required()->maxLength(5000)
            ->password()->revealable(false)->autocomplete('new-password');
    }

    /** S5: once, in this answer, as an event of the browser. It is in no state of the page. */
    protected function showVerifyToken(#[\SensitiveParameter] string $token, string $address): void
    {
        $this->dispatch('verify-token-made', token: $token, address: $address);
    }

    /**
     * Do an act of a service. It returns nothing, because Filament sends what an action returns to the browser: a row, with
     * columns that the page does not show.
     */
    protected function attempt(Action $action, callable $act, ?string $done = null): void
    {
        $this->outcome($action, $act, $done);
    }

    /**
     * The same for the few that need what the act made. A refusal goes beside its field and the form stays open, or into a
     * message when it belongs to none.
     *
     * @template T
     *
     * @param  callable(): T  $act
     * @param  string|null  $title  what to say afterwards instead of "Saved"
     * @return T
     */
    protected function outcome(Action $action, callable $act, ?string $title = null): mixed
    {
        try {
            $done = $act();
        } catch (ChannelRefused $e) {
            $this->refuse($action, $e);
        } finally {
            $this->forget();
        }
        Notification::make()->success()->title($title ?? __('Saved'))->send();

        return $done;
    }

    /** What this request has read is old after an act. */
    abstract protected function forget(): void;

    private function refuse(Action $action, ChannelRefused $e): never
    {
        $index = array_key_last($this->mountedActions);
        $fields = $this->mountedActions[$index]['data'] ?? [];
        if ($e->field !== null && array_key_exists($e->field, $fields)) {
            throw ValidationException::withMessages(["mountedActions.{$index}.data.{$e->field}" => $e->getMessage()]);
        }
        Notification::make()->danger()->title($e->getMessage())->send();
        $fields === [] ? $action->cancel() : $action->halt();
    }
}
