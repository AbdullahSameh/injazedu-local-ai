<?php

namespace App\Http\Middleware;

use Closure;
use Filament\Http\Middleware\Authenticate;
use Illuminate\Http\RedirectResponse;
use Symfony\Component\HttpKernel\Exception\HttpException;

class AuthenticatePanel extends Authenticate
{
    public function handle($request, Closure $next, ...$guards)
    {
        $response = parent::handle($request, $next, ...$guards);

        // Filament's redirect from the old dashboard to the first tenant drops the query.
        if ($request->routeIs('filament.admin.tenant') && $response instanceof RedirectResponse) {
            $query = $request->server('QUERY_STRING', '');
            if ($query !== '') {
                $response->setTargetUrl($response->getTargetUrl().'?'.$query);
            }
        }

        return $response;
    }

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
