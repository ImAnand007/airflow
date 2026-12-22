import AppKit
import AuthenticationServices
import Foundation

@MainActor
protocol RouterWebAuthenticationSession: AnyObject {
    func authenticate(url: URL, callbackScheme: String) async throws -> URL
}

@MainActor
final class SystemRouterWebAuthenticationSession: NSObject, RouterWebAuthenticationSession,
    ASWebAuthenticationPresentationContextProviding {
    private var session: ASWebAuthenticationSession?

    private var pending: CheckedContinuation<URL, Error>?

    func authenticate(url: URL, callbackScheme: String) async throws -> URL {
        try await withTaskCancellationHandler {
            try Task.checkCancellation()
            return try await withCheckedThrowingContinuation { continuation in
                pending = continuation
                start(url: url, scheme: callbackScheme)
            }
        } onCancel: {
            Task { @MainActor in
                self.session?.cancel()
                self.finish(.failure(RouterAuthorizationError.cancelled))
            }
        }
    }

    private func start(url: URL, scheme: String) {
        let session = ASWebAuthenticationSession(url: url, callbackURLScheme: scheme,
                                                  completionHandler: Self.callback { [weak self] result in
            self?.finish(result)
        })
        session.presentationContextProvider = self
        self.session = session
        if !session.start() {
            finish(.failure(RouterAuthorizationError.authenticationFailed))
        }
    }

    nonisolated static func callback(
        _ finish: @escaping @MainActor @Sendable (Result<URL, Error>) -> Void
    ) -> @Sendable (URL?, Error?) -> Void {
        { url, error in
            Task { @MainActor in
                if let error { finish(.failure(authorizationError(for: error))) }
                else if let url { finish(.success(url)) }
                else { finish(.failure(RouterAuthorizationError.invalidCallback)) }
            }
        }
    }

    private func finish(_ result: Result<URL, Error>) {
        let continuation = pending
        pending = nil
        session = nil
        continuation?.resume(with: result)
    }

    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        NSApplication.shared.keyWindow ?? NSApplication.shared.mainWindow ?? NSApplication.shared.windows.first
            ?? NSWindow()
    }

    private static func authorizationError(for error: Error) -> RouterAuthorizationError {
        let sessionError = error as NSError

        if sessionError.domain == ASWebAuthenticationSessionErrorDomain,
           sessionError.code == ASWebAuthenticationSessionError.canceledLogin.rawValue {
            return .cancelled
        }

        return .authenticationFailed
    }
}
