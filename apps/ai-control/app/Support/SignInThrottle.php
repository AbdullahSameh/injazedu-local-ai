<?php

namespace App\Support;

use Closure;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\RateLimiter;

final class SignInThrottle
{
    private const ATTEMPTS = 5;

    private const SECONDS = 900;

    private readonly string $key;

    public function __construct(string $email)
    {
        $this->key = 'sign-in:account:'.hash('sha256', strtolower(trim($email)));
    }

    // File cache increments are read-modify-write. Serialize checks and changes per account.
    public function synchronized(Closure $callback): mixed
    {
        return Cache::lock($this->key.':mutex', 30)->block(10, $callback);
    }

    public function locked(): bool
    {
        return RateLimiter::tooManyAttempts($this->key, self::ATTEMPTS);
    }

    public function firstRefusal(): bool
    {
        return Cache::add($this->key.':reported', true, RateLimiter::availableIn($this->key));
    }

    public function fail(): void
    {
        // Keep a rolling window of at most four previous failures. Laravel's timer
        // otherwise starts at the first failure and shortens the eventual lock.
        $now = now()->timestamp;
        $times = array_filter(Cache::get($this->key.':times', []), fn (int $time) => $time > $now - self::SECONDS);
        $times[] = $now;
        Cache::put($this->key.':times', array_values($times), self::SECONDS);
        RateLimiter::clear($this->key);
        RateLimiter::increment($this->key, self::SECONDS, count($times));
    }

    public function clear(): void
    {
        RateLimiter::clear($this->key);
        Cache::forget($this->key.':times');
        Cache::forget($this->key.':reported');
    }
}
