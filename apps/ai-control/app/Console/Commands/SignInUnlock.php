<?php

namespace App\Console\Commands;

use App\Models\User;
use App\Support\Audit;
use App\Support\SignInThrottle;
use Illuminate\Console\Command;

class SignInUnlock extends Command
{
    protected $signature = 'app:sign-in-unlock {email}';

    protected $description = 'Lift the sign-in limit for an email address';

    public function handle(): int
    {
        $email = trim($this->argument('email'));
        $throttle = new SignInThrottle($email);
        $event = $throttle->synchronized(function () use ($email, $throttle) {
            $id = User::where('email', $email)->value('id');
            $throttle->clear();

            return Audit::record('sign_in.unlocked', null, null, 'system', $id ? 'user' : null, $id, []);
        });

        $id = $event->subject_id ?? 'NULL';
        $this->line("user_id=$id audit_event_id={$event->id}");

        return self::SUCCESS;
    }
}
