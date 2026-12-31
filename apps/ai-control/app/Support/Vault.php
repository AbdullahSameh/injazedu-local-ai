<?php

namespace App\Support;

use App\Models\VaultSecret;
use Illuminate\Database\QueryException;
use Illuminate\Support\Facades\DB;
use SensitiveParameter;

/**
 * The one place of the panel that touches a secret's value (PF-M4b, specs/022 contracts/vault.md S). It seals the value for the
 * public half of each service's key, and nobody without the private half can open it, the panel included.
 *
 * Every parameter that holds a value is marked, so that no stack trace shows it.
 */
final class Vault
{
    public const APP_SECRET = 'app_secret';

    public const VERIFY_TOKEN = 'verify_token';

    public const ACCESS_TOKEN = 'access_token';

    /** S1: which services need which kind. The database refuses any other pair. */
    public const READERS = [
        self::APP_SECRET => ['ingress', 'worker'],
        self::VERIFY_TOKEN => ['ingress'],
        self::ACCESS_TOKEN => ['worker'],
    ];

    private const MAX_LENGTH = 4096;

    /** Who opens the PIN of a registration (023 contracts/asking-meta.md R2). */
    private const PIN_READER = 'worker';

    /**
     * S4: the value without what copying put around it, or null if it cannot be one. Meta's secrets are plain letters, digits
     * and signs, so a space or an invisible character inside means that something else was copied.
     */
    public static function clean(#[SensitiveParameter] string $typed): ?string
    {
        $value = preg_replace('/\A[\s\p{Z}\p{C}]+|[\s\p{Z}\p{C}]+\z/u', '', $typed);

        return is_string($value) && preg_match('/\A[\x21-\x7E]{1,'.self::MAX_LENGTH.'}\z/', $value) === 1 ? $value : null;
    }

    /** S5: enough to tell two values apart, and nothing to open them with. */
    public static function fingerprint(#[SensitiveParameter] string $value): string
    {
        return substr(hash('sha256', $value), 0, 8);
    }

    /** S7: 48 hex digits. */
    public static function newVerifyToken(): string
    {
        return bin2hex(random_bytes(24));
    }

    /** S2: refuse before anything is written. */
    public static function requireKeys(string $kind): void
    {
        self::keysFor($kind);
    }

    /** S1–S3: store the value of a secret that was just added, sealed once for each of its readers. */
    public static function store(VaultSecret $secret, #[SensitiveParameter] string $value): void
    {
        try {
            self::seal($secret, $value);
        } catch (QueryException $e) {
            if (! str_contains($e->getMessage(), 'vault_key_retired')) {
                throw $e;
            }
            // The key was rotated in this moment. The new one is there now.
            self::seal($secret, $value);
        } finally {
            sodium_memzero($value);
        }
    }

    /**
     * The PIN of one question to Meta (CM-M2 D-CM-49). It is no secret of ours to keep: it stands on the question's row, for the
     * worker alone, until the worker takes the question.
     *
     * @return array{key: int, sealed: string} the key's id, and the sealed value as hex
     */
    public static function sealPin(#[SensitiveParameter] string $pin): array
    {
        $keys = self::keysOf([self::PIN_READER]);

        return ['key' => (int) array_key_first($keys), 'sealed' => bin2hex(sodium_crypto_box_seal($pin, sodium_hex2bin(reset($keys))))];
    }

    private static function seal(VaultSecret $secret, #[SensitiveParameter] string $value): void
    {
        $keys = self::keysFor($secret->kind);
        // A savepoint, so that a refusal leaves the act's own transaction usable.
        DB::transaction(function () use ($secret, $value, $keys): void {
            foreach ($keys as $id => $publicHalf) {
                DB::insert(
                    "INSERT INTO vault_sealed (secret_id, key_id, sealed) VALUES (?, ?, decode(?, 'hex'))",
                    [$secret->getKey(), $id, bin2hex(sodium_crypto_box_seal($value, sodium_hex2bin($publicHalf)))],
                );
            }
        });
    }

    /** @return array<int, string> the current public halves, as hex, by the key's id */
    private static function keysFor(string $kind): array
    {
        return self::keysOf(self::READERS[$kind]);
    }

    /**
     * @param  list<string>  $readers
     * @return array<int, string>
     */
    private static function keysOf(array $readers): array
    {
        $keys = DB::table('vault_keys')->whereNull('retired_at')->whereIn('reader', $readers)
            ->selectRaw("id, encode(public_key, 'hex') AS half")->pluck('half', 'id')->all();
        if (count($keys) !== count($readers)) {
            throw new VaultHasNoKey;
        }

        return $keys;
    }
}
