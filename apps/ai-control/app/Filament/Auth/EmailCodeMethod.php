<?php

namespace App\Filament\Auth;

use App\Notifications\SecurityCode;
use App\Services\MailTest;
use App\Services\SignInSecurity;
use Closure;
use Filament\Actions\Action;
use Filament\Auth\MultiFactor\Email\Contracts\HasEmailAuthentication;
use Filament\Auth\MultiFactor\Email\EmailAuthentication;
use Filament\Forms\Components\OneTimeCodeInput;
use Filament\Notifications\Notification;
use Illuminate\Contracts\Auth\Authenticatable;
use Illuminate\Support\Facades\Log;
use SensitiveParameter;
use Throwable;

/**
 * Filament's email code, answering our settings (PF-M3.1 T954, D-PF-78, contract S5, S7, M3). It is on for a person only
 * when `SignInSecurity` offers it, so a switch needs no restart. There is nothing to set up: the code goes to the
 * account's own address and lives 10 minutes. Two can be requested a minute. A code that cannot be sent shows a message
 * on the code form and is never counted as a wrong code; the log holds the account's id and the kind of error.
 */
class EmailCodeMethod extends EmailAuthentication
{
    protected int $codeExpiryMinutes = 10;

    protected string $codeNotification = SecurityCode::class;

    private bool $lastSendFailed = false;

    public function isEnabled(Authenticatable $user): bool
    {
        return in_array(SignInSecurity::EMAIL_CODE, app(SignInSecurity::class)->offered($user), true);
    }

    /** @return array<Action> There is nothing to set up or switch off. */
    public function getActions(): array
    {
        return [];
    }

    public function getManagementSchemaComponents(): array
    {
        return [];
    }

    public function sendCode(HasEmailAuthentication $user): bool
    {
        $this->lastSendFailed = false;

        if (app(MailTest::class)->refusal() !== null) {
            return $this->failed($user, 'MailRefused');
        }

        try {
            return parent::sendCode($user);
        } catch (Throwable $e) {
            return $this->failed($user, $e::class);
        }
    }

    private function failed(HasEmailAuthentication $user, string $kind): bool
    {
        $this->lastSendFailed = true;
        // The account's id and the kind of error. Never the address, the code or the server's own message (N1).
        Log::warning('security code not sent', ['user_id' => $user->getKey(), 'error' => $kind]);

        return false;
    }

    public function beforeChallenge(Authenticatable $user): void
    {
        if (! $this->sendCode($user) && $this->lastSendFailed) {
            $this->notifyNotSent();
        }
    }

    private function notifyNotSent(): void
    {
        Notification::make()
            ->title(__('We could not send your code'))
            ->body(__('Ask for it again, or use your authenticator if you have one.'))
            ->danger()
            ->send();
    }

    /** @param  Authenticatable&HasEmailAuthentication  $user */
    public function getChallengeFormComponents(Authenticatable $user): array
    {
        return [
            OneTimeCodeInput::make('code')
                ->label(__('filament-panels::auth/multi-factor/email/provider.login_form.code.label'))
                ->submitOnCompletion()
                ->validationAttribute('code')
                ->belowContent(Action::make('resend')
                    ->label(__('filament-panels::auth/multi-factor/email/provider.login_form.code.actions.resend.label'))
                    ->link()
                    ->action(function () use ($user): void {
                        if ($this->sendCode($user)) {
                            Notification::make()
                                ->title(__('filament-panels::auth/multi-factor/email/provider.login_form.code.actions.resend.notifications.resent.title'))
                                ->success()->send();

                            return;
                        }
                        $this->lastSendFailed ? $this->notifyNotSent() : Notification::make()
                            ->title(__('filament-panels::auth/multi-factor/email/provider.login_form.code.actions.resend.notifications.throttled.title'))
                            ->danger()->send();
                    }))
                ->required()
                ->rule(function () use ($user): Closure {
                    return function (string $attribute, #[SensitiveParameter] $value, Closure $fail) use ($user): void {
                        if (is_string($value) && $this->verifyCode($value, $user)) {
                            return;
                        }

                        $fail(__('filament-panels::auth/multi-factor/email/provider.login_form.code.messages.invalid'));
                    };
                }),
        ];
    }
}
