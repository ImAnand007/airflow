import Foundation

final class Stream: NSObject, URLSessionDataDelegate {
    enum Chunk: Sendable {
        case headers(HTTPURLResponse), bytes(Data)
    }

    let channel = AsyncThrowingStream<Chunk, Error>.makeStream()

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse,
                    completionHandler: @escaping @Sendable (URLSession.ResponseDisposition) -> Void) {
        guard let response = response as? HTTPURLResponse else {
            channel.continuation.finish(throwing: SetupIssue.network)
            completionHandler(.cancel)
            return
        }
        channel.continuation.yield(.headers(response))
        completionHandler(.allow)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        channel.continuation.yield(.bytes(data))
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        channel.continuation.finish(throwing: error)
    }
}
