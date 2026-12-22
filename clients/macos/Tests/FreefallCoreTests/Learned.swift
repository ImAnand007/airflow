import FreefallCore
import FreefallProtocol
import Foundation
import Testing

private let listed = Learned(file: "/world.yaml", apps: [Learned.App(name: "Finder", skills: 2)])

@Test(arguments: [LearnedSharing.Direction.exporting, .importing])
func aFileIsSentOnceAndItsAnswerSaysHowManySkillsMoved(direction: LearnedSharing.Direction) async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()

    await session.shareLearned(direction, path: "/skills.yaml")
    await session.shareLearned(direction, path: "/other.yaml")
    #expect(await session.status.learnedSharing == .running(direction))

    pipe.receive(Data(#"{"v":1,"type":"learned","file":"/world.yaml","apps":[],"shared":3}"#.utf8))
    let answered = try #require(await updates.next())
    #expect(answered.learnedSharing == .done(direction, skills: 3))

    let file = SharedFile(path: "/skills.yaml")
    let commands = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(commands.contains(direction == .exporting ? .learnedExport(file) : .learnedImport(file)))
    #expect(!commands.contains { $0 == .learnedExport(SharedFile(path: "/other.yaml")) })
    #expect(!commands.contains { $0 == .learnedImport(SharedFile(path: "/other.yaml")) })
    await pipe.close()
}

@Test(.timeLimit(.minutes(1))) func aListingAsksTheCoreAndKeepsItsAnswer() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()

    await session.listLearned()
    pipe.receive(try encode(CoreMessage.learned(listed)))
    let answered = try #require(await updates.next())

    #expect(answered.learned == listed)
    #expect(answered.learnedSharing == .idle)
    #expect(try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }.contains(.learnedList))
    await pipe.close()
}

@Test func aListingThatArrivesFirstLeavesTheFileWaiting() {
    var status = CoreStatus()
    status.beginLearnedSharing(.exporting)

    status.apply(.learned(listed))

    #expect(status.learned == listed)
    #expect(status.learnedSharing == .running(.exporting))
}

@Test func aRefusedFileFailsAndKeepsWhatWasListed() throws {
    var status = CoreStatus()
    status.apply(.learned(listed))
    status.beginLearnedSharing(.importing)
    let refusal = #"{"v":1,"type":"error","message":"this file holds nothing","fatal":false}"#

    status.apply(try #require(try CoreMessage.decode(line: Data(refusal.utf8))))

    #expect(status.learnedSharing == .failed(.importing))
    #expect(status.learned == listed)
}

@Test func anErrorWhileNoFileIsWaitingChangesNothing() throws {
    var status = CoreStatus()
    let unrelated = #"{"v":1,"type":"error","message":"microphone is busy","fatal":false}"#

    status.apply(try #require(try CoreMessage.decode(line: Data(unrelated.utf8))))

    #expect(status.learnedSharing == .idle)
}
