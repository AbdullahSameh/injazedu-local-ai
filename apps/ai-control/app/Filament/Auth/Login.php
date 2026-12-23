<?php

namespace App\Filament\Auth;

use App\Models\User;
use App\Services\SignInSecurity;
use App\Services\SignInStamp;
use App\Support\Audit;
use App\Support\SignInThrottle;
use Filament\Auth\Http\Responses\Contracts\LoginResponse;
use Filament\Auth\Pages\Login as BaseLogin;
use Filament\Facades\Filament;
use Filament\Notifications\Notification;
use Illuminate\Validation\ValidationException;

class Login extends BaseLogin
{
    public function mount(): void
    {
        parent::mount();

        // `RequireSignInLevel` sent this browser here because its session no longer meets what the person must pass (S8).
        if (session()->pull('sign_in_again')) {
            Notification::make()
                ->title(__('Please sign in again'))
                ->body(__('The sign-in rules changed, and this browser no longer meets them.'))
                ->warning()
                ->send();
        }
    }

    public function authenticate(): ?LoginResponse
    {
        $email = $this->data['email'] ?? null;
        if (! is_string($email) || blank($email)) {
            return parent::authenticate(); // Form validation, no credential check.
        }

        $throttle = new SignInThrottle($email);

        return $throttle->synchronized(function () use ($throttle, $email): ?LoginResponse {
            if ($throttle->locked()) {
                if ($throttle->firstRefusal()) {
                    $id = User::where('email', trim($email))->value('id');
                    Audit::record(
                        'sign_in.locked', null, null, 'user', $id ? 'user' : null, $id,
                        ['panel' => Filament::getCurrentOrDefaultPanel()->getId()],
                    );
                }

                $this->throwFailureValidationException();
            }

            try {
                $response = parent::authenticate();
            } catch (ValidationException $exception) {
                // Filament fires Failed for rejected credentials, but only validates
                // the challenge form for a bad TOTP or recovery code.
                if ($exception->validator->errors()->has('data.multiFactor.*')) {
                    $this->fireFailedEvent(Filament::auth(), $this->getUserUndertakingMultiFactorAuthentication(), []);
                    $throttle->fail();
                } elseif ($exception->validator->failed() === [] && $exception->validator->errors()->has('data.email')) {
                    // Filament's credential rejection uses withMessages(). A failed
                    // form rule (e.g. invalid email syntax) never checked credentials.
                    $throttle->fail();
                }

                throw $exception;
            }

            // A challenge prompt or a Filament rate-limit refusal returns null.
            if ($response !== null) {
                $throttle->clear();
                $this->writeStamp();
            }

            return $response;
        });
    }

    /** Remember how this browser signed in: the method it passed, and whether only an authenticator can go on (D-PF-76, D-PF-77). */
    private function writeStamp(): void
    {
        $user = Filament::auth()->user();
        if (! $user instanceof User) {
            return;
        }

        $security = app(SignInSecurity::class);
        $plan = $security->plan($user);
        $method = SignInSecurity::PASSWORD;
        if (filled($this->userUndertakingMultiFactorAuthentication)) {
            // The person passed a challenge: the one they picked, or the only one offered.
            $picked = $this->data['multiFactor']['provider'] ?? null;
            $method = is_string($picked) && in_array($picked, $plan['offered'], true) ? $picked : ($plan['offered'][0] ?? $method);
        }

        app(SignInStamp::class)->write(
            request(), $user, $method, (bool) ($this->data['remember'] ?? false), mustSetUp: $plan['must_set_up'],
        );
    }
}
