<?php

namespace App\Filament\Auth;

use App\Models\User;
use App\Support\Audit;
use App\Support\SignInThrottle;
use Filament\Auth\Http\Responses\Contracts\LoginResponse;
use Filament\Auth\Pages\Login as BaseLogin;
use Filament\Facades\Filament;
use Illuminate\Validation\ValidationException;

class Login extends BaseLogin
{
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
            }

            return $response;
        });
    }
}
