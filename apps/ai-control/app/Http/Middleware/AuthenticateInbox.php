<?php

namespace App\Http\Middleware;

use Filament\Http\Middleware\Authenticate;
use Symfony\Component\HttpKernel\Exception\HttpException;

class AuthenticateInbox extends Authenticate
{
    protected function authenticate($request, array $guards): void
    {
        try {
            parent::authenticate($request, $guards);
        } catch (HttpException $exception) {
            // Filament checks panel entry before IdentifyTenant. Hide the tenant address
            // even when the user just lost their last active membership.
            if ($exception->getStatusCode() === 403 && $request->route()->hasParameter('tenant')) {
                abort(404);
            }

            throw $exception;
        }
    }
}
