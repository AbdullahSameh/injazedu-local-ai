<?php

namespace App\Notifications;

use Illuminate\Notifications\Messages\MailMessage;
use Illuminate\Notifications\Notification;
use SensitiveParameter;

/**
 * The one mail the panel sends (PF-M3.1 T954, D-PF-79, contract M1, N2): a sign-in code, or the test of the mail
 * settings. It goes at once, to the account's own address, in the language of the page, and says what the code is for,
 * how long it lives, and to ignore it if it was not asked for. A test fails on any other use of mail (SecurityMailTest).
 */
class SecurityCode extends Notification
{
    public function __construct(
        #[SensitiveParameter] public readonly string $code,
        public readonly int $codeExpiryMinutes,
        public readonly bool $test = false,
    ) {}

    /** @return list<string> */
    public function via(object $notifiable): array
    {
        return ['mail'];
    }

    public function toMail(object $notifiable): MailMessage
    {
        return (new MailMessage)
            ->subject($this->test ? __('Test of the sign-in mail') : __('Your sign-in code'))
            ->line($this->test
                ? __('This is the test of the sign-in mail. Type this code on the System security screen to confirm it:')
                : __('Your code to sign in is:'))
            ->line($this->code)
            ->line(trans_choice('The code works once and expires in :count minute.|The code works once and expires in :count minutes.', $this->codeExpiryMinutes))
            ->line(__('If it was not you, ignore this message. Nobody can sign in without the code and your password.'));
    }
}
